#!/usr/bin/env python3
"""report-delivery-digest — close the produced->delivered visibility gap
(card lab-report-delivery-digest, follow-up to KNB-0070).

Reads the generated report ledger (docs/ssot/generated/report-ledger.yml,
written by scripts/report-ledger.py) and diffs it against a small state
file to find requests that NEWLY transitioned into `produced` or
`delivered` since the last run. Emits a compact digest and posts it
through the existing channels — no new notify path. A standing
event-coverage table (stage/verdict splits + cataloged-not-studied
backlog, built fresh each run by scripts/event-coverage.py --json —
ops-loop-closure-batch FIX 2) rides every digest; a coverage count move
re-surfaces the post even with no new deliveries.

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
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
LEDGER_YML = REPO / "docs/ssot/generated/report-ledger.yml"
STATE_JSON = REPO / "data/report-ledger-digest-state.json"
COVERAGE_SCRIPT = REPO / "scripts/event-coverage.py"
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


def _new_state(ledger: dict, coverage_sig: str | None = None) -> dict:
    requests = {}
    for r in ledger.get("requests") or []:
        rid = str(r.get("request_id") or "")
        if rid:
            requests[rid] = {"status": _sig(r),
                             "at": datetime.now(UTC).isoformat(timespec="seconds")}
    st = {"requests": requests}
    if coverage_sig:
        st["coverage_sig"] = coverage_sig
    return st


def coverage_doc(timeout: int = 90) -> dict | None:
    """Reuse scripts/event-coverage.py's own build via its --json CLI —
    the digest renders the generator's counts, never a parallel
    computation (ops-loop-closure-batch FIX 2). None on any failure —
    a coverage hiccup must not kill the delivery digest."""
    try:
        out = subprocess.run(
            [sys.executable, str(COVERAGE_SCRIPT), "--json"],
            capture_output=True, text=True, timeout=timeout,
            cwd=str(REPO))
    except Exception as e:
        print(f"warn: event-coverage run failed: {e}", file=sys.stderr)
        return None
    if out.returncode != 0:
        print(f"warn: event-coverage rc={out.returncode}: "
              f"{out.stderr.strip()[:200]}", file=sys.stderr)
        return None
    try:
        return json.loads(out.stdout)
    except ValueError as e:
        print(f"warn: event-coverage json parse failed: {e}",
              file=sys.stderr)
        return None


def coverage_sig(cov: dict | None) -> str | None:
    """Stable signature of the counts the digest surfaces — a change
    means a class moved stage/verdict or the not-studied backlog
    shifted, which is exactly what should re-surface the table."""
    if not cov:
        return None
    payload = {"s": cov.get("stage_counts") or {},
               "v": cov.get("verdict_counts") or {},
               "b": len(cov.get("backlog_cataloged_not_studied") or []),
               "o": len(cov.get("store_orphans_no_taxonomy_row") or [])}
    return hashlib.sha1(json.dumps(payload, sort_keys=True)
                        .encode()).hexdigest()[:16]


def render_coverage(cov: dict | None) -> list:
    """Standing event-coverage section — one compact table of counts
    straight from the generator's doc: stage split, verdict split,
    cataloged-not-studied backlog size (+ top classes)."""
    if not cov:
        return []
    stages = cov.get("stage_counts") or {}
    stage_names = cov.get("stages") or list(stages)
    verdicts = cov.get("verdict_counts") or {}
    backlog = cov.get("backlog_cataloged_not_studied") or []
    n_cls = len(cov.get("classes") or [])
    stage_bits = " · ".join(f"{s} {stages.get(s, 0)}"
                            for s in stage_names)
    vbits = " · ".join(f"{v} {n}" for v, n in verdicts.items()
                       if n and v != "n/a")
    gen = str(cov.get("generated_at") or "")[:10]
    lines = [f"event coverage — {n_cls} classes"
             + (f" ({gen})" if gen else "") + ":",
             f"  stages: {stage_bits}"]
    if vbits:
        lines.append(f"  verdicts: {vbits}")
    if backlog:
        top = ", ".join(str(b.get("class") or "?")
                        for b in backlog[:3])
        more = (f" +{len(backlog) - 3} more"
                if len(backlog) > 3 else "")
        lines.append(f"  cataloged-not-studied: {len(backlog)}"
                     f" — top: {top}{more}")
    else:
        lines.append("  cataloged-not-studied: 0")
    return lines


def render_digest(d: dict, ledger: dict, now: datetime,
                  coverage: dict | None = None) -> str:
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
    cov_lines = render_coverage(coverage)
    if cov_lines:
        # standing coverage table (ops-loop-closure-batch FIX 2) — the
        # delivery delta keeps a tighter head budget so the whole
        # brief stays ~20 lines
        return "\n".join(lines[:14] + cov_lines
                         + [f"full ledger: {LEDGER_URL}"])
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
                 card: str, cov_moved: bool = False,
                 cov_sig: str | None = None) -> bool:
    """One milestone event -> Telegram via /publish fan-out (same door as
    unattended-report.py). visibility=members is required for the
    telegram sink surface; content is report titles only."""
    n_new = len(d["new"])
    n_await = len(d["awaiting"])
    first = _label(d["new"][0]) if d["new"] else "none"
    title = (f"report-ledger digest {day}: {n_new} new delivery"
             f"{'s' if n_new != 1 else ''}, {n_await} awaiting")
    if cov_moved and not n_new:
        title += " +coverage move"
    body = (f"{digest}\n\nfirst: {first}\nledger: {LEDGER_URL}")
    key_src = (f"{day}|{n_new}|{n_await}|{first}|{cov_sig or ''}")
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
    # standing event-coverage section (ops-loop-closure-batch FIX 2):
    # fresh build via the generator's own --json every run; a coverage
    # count move re-surfaces the table even with no new deliveries
    cov = coverage_doc()
    csig = coverage_sig(cov)
    now = datetime.now(ICT)
    digest = render_digest(d, ledger, now, coverage=cov)

    if args.json:
        print(json.dumps({"digest": digest, "new": len(d["new"]),
                          "awaiting": len(d["awaiting"]),
                          "baseline": d["baseline"],
                          "coverage_sig": csig}, indent=2,
                         ensure_ascii=False))
    else:
        print(digest)

    if args.dry_run:
        print("(dry-run — no state write, no posts)")
        return 0

    # state always advances on a real run — a failed post must not make
    # the next run re-report the same transitions forever
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(_new_state(ledger, csig), indent=1) + "\n")

    if d["baseline"]:
        print("baseline seeded — next run reports deltas only")
        return 0
    prev_cov = (state or {}).get("coverage_sig")
    cov_moved = bool(csig and csig != prev_cov)
    if not d["new"] and not cov_moved and not args.force_post:
        print("no new transitions or coverage moves — nothing posted")
        return 0
    if args.no_post:
        return 0

    ok = post_publish(digest, d, args.api, f"{now:%Y-%m-%d}", args.card,
                      cov_moved=cov_moved, cov_sig=csig)
    print(f"publish ({args.card} comms + telegram): "
          f"{'sent' if ok else 'FAILED'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
