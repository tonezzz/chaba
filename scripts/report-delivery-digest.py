#!/usr/bin/env python3
"""report-delivery-digest — close the produced->delivered visibility gap
(card lab-report-delivery-digest, follow-up to KNB-0070).

Reads the generated report ledger (docs/ssot/generated/report-ledger.yml,
written by scripts/report-ledger.py) and diffs it against a small state
file to find requests that NEWLY transitioned into `produced` or
`delivered` since the last run. Emits a compact digest (<20 lines) and
posts it through the existing channels — no new notify path:

  ONE /publish milestone to board-api (same door as
  scripts/board/unattended-report.py). The fan-out covers both required
  surfaces: the `board` sink writes the audit comm onto the standing
  card (--card, default lab-report-request-ledger) and the `telegram`
  sink pushes the notification — the server-side noise policy
  (scripts/board/publication.py) debounces; the digest is a real
  notification, not a heartbeat, so milestone is the right kind.

State: data/report-ledger-digest-state.json (gitignored — per-host
runtime state, correct for the writer host that runs the nightly job).
First run seeds the baseline silently (prints counts, posts nothing);
every later run reports only transitions since then. Run twice -> the
second run shows "no new report deliveries".

Usage:
    report-delivery-digest.py [--dry-run] [--json] [--api URL]
        [--ledger PATH] [--state PATH] [--card ID] [--no-post]
        [--force-post]

Env:
    KANBAN_PUBLISH_API   board-api base (default http://127.0.0.1:8787 —
                         the writer host; use the tailnet URL for manual
                         runs from other hosts)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
LEDGER_YML = REPO / "docs/ssot/generated/report-ledger.yml"
STATE_JSON = REPO / "data/report-ledger-digest-state.json"
PUBLISH_API = os.environ.get(
    "KANBAN_PUBLISH_API", "http://127.0.0.1:8787").rstrip("/")
LEDGER_URL = "https://idc03.taila0626a.ts.net:10000/report-ledger"
STANDING_CARD = "lab-report-request-ledger"
ICT = timezone(timedelta(hours=7))
UTC = timezone.utc
NOTIFY_STATUSES = ("produced", "delivered")
MAX_ITEMS = 8


def _load_ledger(path: Path) -> dict:
    return yaml.safe_load(path.read_text()) or {}


def _load_state(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def _sig(request: dict) -> str:
    return str(request.get("status") or "")


def _label(request: dict) -> str:
    ask = " ".join(str(request.get("ask") or "").split())
    if len(ask) > 72:
        ask = ask[:69].rstrip() + "…"
    rid = str(request.get("request_id") or "")
    tag = rid.split(":", 1)[-1] if ":" in rid else rid
    age = request.get("age_days")
    suffix = f" ({age}d)" if isinstance(age, int) else ""
    return f"{ask or tag}{suffix}"


def diff(ledger: dict, state: dict | None) -> dict:
    """Return {new: [requests], awaiting: [requests], baseline: bool}."""
    requests = ledger.get("requests") or []
    prev = (state or {}).get("requests") or {}
    baseline = state is None
    new, awaiting = [], []
    for r in requests:
        rid = str(r.get("request_id") or "")
        if not rid:
            continue
        status = _sig(r)
        old = prev.get(rid)
        old_status = old.get("status") if isinstance(old, dict) else None
        if status in NOTIFY_STATUSES and old_status != status:
            # baseline seeds everything as 'seen' below — but a request
            # absent from a NON-baseline state is genuinely new to us
            if not baseline or old_status is None:
                new.append(r)
        if status == "produced":
            awaiting.append(r)
    awaiting.sort(key=lambda r: -(r.get("age_days") or 0))
    return {"new": new, "awaiting": awaiting, "baseline": baseline}


def _new_state(ledger: dict) -> dict:
    requests = {}
    for r in ledger.get("requests") or []:
        rid = str(r.get("request_id") or "")
        if rid:
            requests[rid] = {"status": _sig(r),
                             "at": datetime.now(UTC).isoformat(timespec="seconds")}
    return {"requests": requests}


def render_digest(d: dict, ledger: dict, now: datetime) -> str:
    new = d["new"]
    awaiting = d["awaiting"]
    summary = (ledger.get("summary") or {}).get("by_status") or {}
    lines = [
        f"report-ledger digest — {now:%Y-%m-%d %H:%M} ICT",
        f"ledger: {summary.get('delivered', 0)} delivered / "
        f"{summary.get('produced', 0)} produced / "
        f"{summary.get('open', 0)} open",
    ]
    if d["baseline"]:
        lines.append("baseline run — state seeded, nothing posted")
        return "\n".join(lines)
    if not new:
        lines.append("no new report deliveries since last run")
    else:
        delivered = [r for r in new if _sig(r) == "delivered"]
        produced = [r for r in new if _sig(r) == "produced"]
        if delivered:
            lines.append(f"new delivered ({len(delivered)}):")
            for r in delivered[:MAX_ITEMS]:
                lines.append(f"  + {_label(r)}")
            if len(delivered) > MAX_ITEMS:
                lines.append(f"  … +{len(delivered) - MAX_ITEMS} more")
        if produced:
            lines.append(f"new produced, awaiting delivery ({len(produced)}):")
            for r in produced[:MAX_ITEMS]:
                lines.append(f"  + {_label(r)}")
            if len(produced) > MAX_ITEMS:
                lines.append(f"  … +{len(produced) - MAX_ITEMS} more")
    if awaiting:
        oldest = awaiting[0]
        lines.append(
            f"still awaiting delivery: {len(awaiting)} "
            f"(oldest: {_label(oldest)})")
    lines.append(f"full ledger: {LEDGER_URL}")
    return "\n".join(lines[:19])


def _post(path: str, payload: dict, api: str) -> bool:
    try:
        req = urllib.request.Request(
            f"{api}{path}", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as e:
        print(f"warn: POST {path} failed: {e}", file=sys.stderr)
        return False


def post_publish(digest: str, d: dict, api: str, day: str,
                 card: str) -> bool:
    """One milestone event -> Telegram via /publish fan-out (same door as
    unattended-report.py). visibility=members is required for the
    telegram sink surface; content is report titles only."""
    n_new = len(d["new"])
    n_await = len(d["awaiting"])
    first = _label(d["new"][0]) if d["new"] else "none"
    title = (f"report-ledger digest {day}: {n_new} new delivery"
             f"{'s' if n_new != 1 else ''}, {n_await} awaiting")
    body = (f"{digest}\n\nfirst: {first}\nledger: {LEDGER_URL}")
    key_src = f"{day}|{n_new}|{n_await}|{first}"
    ev = {"kind": "milestone", "title": title, "body": body,
          # /publish resolves the writer via job_actor: ACTORS or a
          # daemon name — needed when the caller isn't loopback
          "from": "report-delivery-digest",
          "source": "report-delivery-digest", "confidence": "observed",
          "visibility": "members", "project": "chaba",
          "card": card,
          "idempotency_key": "report-ledger-digest-" + hashlib.sha1(
              key_src.encode()).hexdigest()[:16],
          "meta": {"lane": "report-ledger"}}
    return _post("/publish", ev, api)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true",
                    help="print the digest, write no state, post nothing")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--api", default=PUBLISH_API)
    ap.add_argument("--ledger", default=str(LEDGER_YML))
    ap.add_argument("--state", default=str(STATE_JSON))
    ap.add_argument("--card", default=STANDING_CARD,
                    help="standing card that receives the board-sink "
                         "audit comm")
    ap.add_argument("--no-post", action="store_true",
                    help="write state + print, skip comms/publish")
    ap.add_argument("--force-post", action="store_true",
                    help="post even when there are no new transitions")
    args = ap.parse_args()

    ledger_path = Path(args.ledger)
    if not ledger_path.exists():
        print(f"error: ledger not found: {ledger_path} — run "
              "scripts/report-ledger.py first", file=sys.stderr)
        return 2
    state_path = Path(args.state)
    ledger = _load_ledger(ledger_path)
    state = _load_state(state_path)
    d = diff(ledger, state)
    now = datetime.now(ICT)
    digest = render_digest(d, ledger, now)

    if args.json:
        print(json.dumps({"digest": digest, "new": len(d["new"]),
                          "awaiting": len(d["awaiting"]),
                          "baseline": d["baseline"]}, indent=2,
                         ensure_ascii=False))
    else:
        print(digest)

    if args.dry_run:
        print("(dry-run — no state write, no posts)")
        return 0

    # state always advances on a real run — a failed post must not make
    # the next run re-report the same transitions forever
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(_new_state(ledger), indent=1) + "\n")

    if d["baseline"]:
        print("baseline seeded — next run reports deltas only")
        return 0
    if not d["new"] and not args.force_post:
        print("no new transitions — nothing posted")
        return 0
    if args.no_post:
        return 0

    ok = post_publish(digest, d, args.api, f"{now:%Y-%m-%d}", args.card)
    print(f"publish ({args.card} comms + telegram): "
          f"{'sent' if ok else 'FAILED'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
