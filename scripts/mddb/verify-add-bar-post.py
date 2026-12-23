#!/usr/bin/env python3
"""verify-add-bar-post.py — re-measure the mddb-cms /v1/add verify bar and
post the verdict to a kanban card via board-api /comment.

Why this exists: card mddb-embed-throughput-idc03-spec-gap's verify item
is time-gated — "sustained /v1/add p95 < 5s over 24h, queue depth < 100,
zero wedge-watchdog restarts". A dispatch that runs before the window
ends can only re-measure a partial window, and re-dispatching every few
hours just to re-run verify-add-bar.py burns runner slots (this spec-gap
chain already did it ~6 times). This script is the payload of a one-shot
transient timer on idc03:

  systemd-run --user --on-calendar="<fire time>" \
    --unit=mddb-embed-verify-24h --collect \
    python3 scripts/mddb/verify-add-bar-post.py

It measures at fire time and drops the verdict + evidence on the card so
merge-sweep / the next dispatch can declare spec_coverage without
another measurement session. After posting it also re-queues the card
(/action do=queue) so the verdict wakes a dispatch promptly instead of
waiting for a human re-arm — do=queue is a no-op on already
queued/running cards, and is skipped when the card is already done.
Read-only apart from that queue verb: journalctl via verify-add-bar.py
+ board-api POST /comment + POST /action. No service, unit, or data
changes.

Actor note: board-api ACTORS = {devin, ada, chaba, tony} — the first
armed revision posted from=mddb-verify-timer which actor() rejects
with 'from must be one of ...', so the verdict would have been lost at
fire time. All posts now go out as from=chaba (the ops identity every
sweep uses); the [verify-bar] text prefix carries the real provenance.

Run on the mddb host (idc03), normally from the exec checkout
~/CascadeProjects/chaba (kept current by chaba-repo-sync). A copy under
~/.local/bin also works — verify-add-bar.py resolves as env
VERIFY_ADD_BAR, then sibling file, then the canonical exec-checkout path.

Usage:
  verify-add-bar-post.py [card-id] [--since "24 hours ago"]
                         [--api URL] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_CARD = "mddb-embed-throughput-idc03-spec-gap"
DEFAULT_API = "http://127.0.0.1:8787"


def find_bar() -> Path:
    candidates = []
    env = os.environ.get("VERIFY_ADD_BAR")
    if env:
        candidates.append(Path(env).expanduser())
    candidates += [
        HERE / "verify-add-bar.py",
        Path.home() / "CascadeProjects" / "chaba" / "scripts" / "mddb"
        / "verify-add-bar.py",
    ]
    for c in candidates:
        if c.is_file():
            return c
    sys.exit("verify-add-bar-post: verify-add-bar.py not found "
             "(set VERIFY_ADD_BAR)")


def measure(bar: Path, since: str) -> tuple[dict | None, int, str]:
    r = subprocess.run(
        ["python3", str(bar), "--host", "localhost",
         "--since", since, "--json"],
        capture_output=True, text=True, timeout=300)
    try:
        return json.loads(r.stdout), r.returncode, ""
    except Exception:
        return None, r.returncode, (r.stdout + "\n" + r.stderr).strip()[:800]


def _num(v) -> str:
    return "?" if v is None else str(v)


def axis_summary(ax: dict) -> str:
    bits = []
    for k in ("p95_s", "fail_fraction", "max", "p95",
              "watchdog_restarts", "cms_service_starts_context"):
        if k in ax:
            bits.append(f"{k}={ax[k]}")
    return " ".join(bits)


def build_comment(d: dict | None, rc: int, err: str,
                  card: str, since: str) -> str:
    stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")
    head = (f"[verify-bar] auto-remeasure {stamp} — transient timer "
            f"mddb-embed-verify-24h, window={since!r}, card={card}")
    if d is None:
        return (f"{head}\nMEASURE-ERROR rc={rc}: {err or 'no json output'}"
                " — verify-add-bar.py did not produce a verdict; "
                "re-dispatch or run scripts/mddb/verify-add-bar.py "
                "manually.")

    v = d.get("verdict") or {}
    overall = str(v.get("overall") or "?").upper()
    m = d.get("measured") or {}
    ol = m.get("ok_latency_s") or {}
    lines = [
        head,
        f"VERDICT={overall} (verify-add-bar rc={rc})",
    ]
    for name, ax in (v.get("axes") or {}).items():
        if isinstance(ax, dict):
            extra = axis_summary(ax)
            lines.append(f"  {name}: {ax.get('result')}"
                         + (f" — {extra}" if extra else ""))
    lines += [
        f"canary probes={_num(m.get('probes_total'))} "
        f"ok={_num(m.get('probes_ok'))} fail={_num(m.get('probes_fail'))} "
        f"all_p95={_num(m.get('all_probe_p95_s'))}s "
        f"ok_p95={_num(ol.get('p95'))}s ok_max={_num(ol.get('max'))}s",
        f"queue depth n={_num(m.get('queue_samples'))} "
        f"p50={_num(m.get('queue_p50'))} p95={_num(m.get('queue_p95'))} "
        f"max={_num(m.get('queue_max'))} "
        f"violations(>=100)={_num(m.get('queue_violations'))}",
        f"watchdog_restarts={_num(m.get('watchdog_restarts'))} "
        f"cms_starts={_num(m.get('cms_starts'))} "
        f"write_timeout_warnings={_num(m.get('write_timeout_warnings'))}",
    ]
    ws = m.get("watchdog_state") or {}
    if ws:
        lines.append(
            f"watchdog state: status={ws.get('last_status')} "
            f"consec_fail={ws.get('consecutive_failures')} "
            f"last_ok={ws.get('last_ok_at')} "
            f"restarts_today={ws.get('restarts_today')}")
    lines.append(
        "Next: PASS -> declare spec_coverage done on the outcome doc / "
        "close per review gates; FAIL -> the failing axes above name the "
        "regressed surface (trail doc "
        "docs/ssot/jobs/mddb/2026-12-22-mddb-embed-verify-24h.yml has the "
        "method).")
    return "\n".join(lines)


def _post_json(api: str, path: str, payload: dict, timeout: int = 30):
    req = urllib.request.Request(
        f"{api.rstrip('/')}/{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()[:300]


def post(api: str, card: str, text: str) -> None:
    status, body = _post_json(api, "comment",
                              {"id": card, "from": "chaba",
                               "text": text})
    print(f"posted to {card}: HTTP {status} {body!r}")


def wake(api: str, card: str) -> None:
    """Re-queue the card so the verdict gets a dispatch without waiting
    for a human re-arm. Skips a done card (a human may have closed it
    after the verdict was measured) and any non-queueable state —
    do=queue itself no-ops on queued/running."""
    try:
        with urllib.request.urlopen(
                f"{api.rstrip('/')}/card/{card}", timeout=15) as r:
            d = json.loads(r.read())
        c = d.get("card", d) if isinstance(d, dict) else {}
        if str(c.get("column") or "") == "done":
            print("wake: card already done — not re-queueing")
            return
    except Exception as e:
        print(f"wake: card fetch failed ({e}) — queueing anyway",
              file=sys.stderr)
    try:
        status, rbody = _post_json(api, "action",
                                   {"id": card, "do": "queue",
                                    "from": "chaba"})
        print(f"wake: queue -> HTTP {status} {rbody!r}")
    except Exception as e:
        print(f"wake: queue failed ({e})", file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("card", nargs="?", default=DEFAULT_CARD)
    ap.add_argument("--since", default="24 hours ago",
                    help="journalctl --since window "
                         "(default '24 hours ago')")
    ap.add_argument("--api", default=os.environ.get("BOARD_API",
                                                    DEFAULT_API))
    ap.add_argument("--dry-run", action="store_true",
                    help="print the comment, do not post")
    a = ap.parse_args()

    bar = find_bar()
    d, rc, err = measure(bar, a.since)
    text = build_comment(d, rc, err, a.card, a.since)
    if a.dry_run:
        print(text)
        print("\n[dry-run] would POST /comment then /action do=queue")
        return 0
    try:
        post(a.api, a.card, text)
    except Exception as e:
        print(f"board-api post failed: {e}", file=sys.stderr)
        print(text, file=sys.stderr)
        return 1
    wake(a.api, a.card)
    return 0


if __name__ == "__main__":
    sys.exit(main())
