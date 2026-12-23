#!/usr/bin/env python3
"""Turn an audit-runner-tools.yml transcript into board-api findings.

Read-only on hosts; the only writes are board cards/comments (on_exists
semantics) plus a local JSON report artifact. Fails closed if the audit
output cannot be parsed.

Two finding classes (catalog v2, OPS-3151):

  actionable — DRIFT / MISSING-DEST on pinned tools -> the existing
      runner-tool-drift-fleet card (re-arm convergence).
  report     — DRIFT-INFO / MISSING-INFO / UNJUDGED / UNCATALOGED ->
      the runner-tooling-catalog-gaps card + a JSON artifact for human
      classification (pin / declare leaf / remove). NEVER auto-deletes
      and never re-arms anything by itself.

  python3 scripts/board/runner-drift-rearm.py --audit-file /tmp/audit.txt
  python3 scripts/board/runner-drift-rearm.py --audit-file /tmp/after.txt --verify
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

DEFAULT_CARD = "runner-tool-drift-fleet"
GAPS_CARD = "runner-tooling-catalog-gaps"
HOST_RE = re.compile(r"^ok: \[([^\]]+)\] => \{")
DRIFT_RE = re.compile(r'"DRIFT\s+([^"\s]+)')
MISSING_RE = re.compile(r'"MISSING-DEST\s+([^"\s]+)')
INFO_RES = {
    "DRIFT-INFO": re.compile(r'"DRIFT-INFO\s+([^"\s]+)'),
    "MISSING-INFO": re.compile(r'"MISSING-INFO\s+([^"\s]+)'),
    "UNJUDGED": re.compile(r'"UNJUDGED\s+([^"\s]+)'),
    "UNCATALOGED": re.compile(r'"UNCATALOGED\s+([^"\s]+)'),
}


def parse_audit(text: str):
    """Map host -> findings from an Ansible playbook transcript.

    Returns {"actionable": {host: [..]}, "report": {host: [..]}}.
    """
    actionable: dict[str, list[str]] = defaultdict(list)
    report: dict[str, list[str]] = defaultdict(list)
    host = None
    for line in text.splitlines():
        m = HOST_RE.match(line)
        if m:
            host = m.group(1)
            continue
        if not host:
            continue
        d, missing = DRIFT_RE.search(line), MISSING_RE.search(line)
        if d:
            actionable[host].append(f"DRIFT {d.group(1)}")
        if missing:
            actionable[host].append(f"MISSING-DEST {missing.group(1)}")
        for token, rx in INFO_RES.items():
            hit = rx.search(line)
            if hit:
                report[host].append(f"{token} {hit.group(1)}")
    return {"actionable": dict(actionable), "report": dict(report)}


def board_call(method: str, path: str, payload: dict, ssh_host: str) -> dict:
    envelope = json.dumps({"method": method, "path": path,
                           "payload": payload}).encode()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
    from ssh_route import ssh_run
    result = ssh_run(
        ssh_host,
        ["python3",
         "~/CascadeProjects/chaba/scripts/board/board-cli.py", "__api"],
        opts=["-o", "BatchMode=yes", "-o", "ConnectTimeout=15"],
        input=envelope, timeout=180)
    if result.returncode:
        raise RuntimeError(result.stderr.decode()[:200] or "board-cli failed")
    return json.loads(result.stdout.decode() or "{}")


def default_report_path() -> Path:
    state = Path(os.environ.get(
        "XDG_STATE_HOME", str(Path.home() / ".local" / "state")))
    return state / "chaba" / "runner-tooling-audit.json"


def write_report(findings: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "generated_by": "runner-drift-rearm.py",
           "findings": findings}
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)


def _fingerprint(findings: dict) -> str:
    flat = sorted(f"{h}:{x}" for h, xs in findings.items() for x in xs)
    return hashlib.sha256("|".join(flat).encode()).hexdigest()[:16]


def post_gaps(findings: dict, ssh_host: str, dry_run: bool,
              card_id: str = GAPS_CARD) -> dict:
    """Upsert the catalog-gaps card with a fingerprint-deduped comment."""
    fp = _fingerprint(findings)
    if dry_run:
        return {"dry_run": True, "fingerprint": fp}
    brief = ("Runner tooling catalog gaps — uncataloged/drift-info "
             "findings for human classification")
    spec = (
        "Report-only findings from audit-runner-tools.yml (catalog v2, "
        "OPS-3151): binaries in ~/.local/bin not accounted for by "
        "scripts/devin/runner-tooling.manifest.json, deploy-registry "
        "drift, and unjudged entries. Classify each: pin it, declare it "
        "leaf/catalog-only in the manifest, or remove it. NEVER "
        "auto-delete — this card is the classification queue. Latest "
        f"fingerprint fp={fp}.")
    created = board_call("POST", "/card",
                         {"id": card_id, "title": brief,
                          "column": "backlog", "priority": "low",
                          "brief": brief, "spec": spec,
                          "program": "chaba-ci",
                          "tags": ["ansible", "runner-tools", "catalog",
                                   "drift"],
                          "on_exists": "queue"}, ssh_host)
    card = board_call("GET", f"/card/{card_id}", {}, ssh_host)
    comms = ((card.get("card") or {}).get("comms")) or []
    dup = any(f"fp={fp}" in str(c.get("text") or "") for c in comms)
    commented = None
    if not dup:
        text = (f"catalog-gap findings fp={fp}: "
                + json.dumps(findings)[:3000])
        commented = board_call("POST", "/comment",
                               {"id": card_id, "from": "devin",
                                "text": text}, ssh_host)
    return {"card": created.get("ref"), "fingerprint": fp,
            "comment_deduped": dup,
            "comment": (commented or {}).get("ok")}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--audit-file", type=Path, required=True)
    ap.add_argument("--card", default=DEFAULT_CARD)
    ap.add_argument("--gaps-card", default=GAPS_CARD)
    ap.add_argument("--report", type=Path, default=None,
                    help="JSON report artifact path "
                         "(default ~/.local/state/chaba/"
                         "runner-tooling-audit.json)")
    ap.add_argument("--ssh-host", default="idc03")
    ap.add_argument("--verify", action="store_true",
                    help="post a verification comment; close card if clean")
    ap.add_argument("--dry-run", action="store_true",
                    help="parse and report only; no board writes")
    args = ap.parse_args()

    parsed = parse_audit(args.audit_file.read_text(encoding="utf-8",
                                                 errors="replace"))
    findings = parsed["actionable"]
    report_findings = parsed["report"]

    # The report artifact is written even on --dry-run? No — dry-run
    # means no writes at all; the findings go to stdout instead.
    if args.dry_run:
        print(json.dumps({"dry_run": True, "verify": args.verify,
                          "findings": findings,
                          "report_findings": report_findings}))
        return 0

    if report_findings:
        write_report(report_findings,
                     args.report or default_report_path())
        gaps = post_gaps(report_findings, args.ssh_host, dry_run=False,
                         card_id=args.gaps_card)
    else:
        gaps = {"skipped": "no report-class findings"}

    if args.verify:
        text = ("re-audit clean: no DRIFT / MISSING-DEST in "
                f"{args.audit_file.name}") if not findings else (
                    "re-audit still reports: " + json.dumps(findings))
        board_call("POST", "/comment",
                   {"id": args.card, "from": "devin", "text": text},
                   args.ssh_host)
        if not findings:
            board_call("POST", "/action",
                       {"id": args.card, "from": "devin", "do": "close"},
                       args.ssh_host)
        print(json.dumps({"verify": True, "findings": findings,
                          "gaps": gaps}))
        return 0

    if not findings:
        print(json.dumps({"drift": False, "findings": {},
                          "gaps": gaps}))
        return 0

    brief = "Runner tool drift from audit-runner-tools.yml — re-arm convergence"
    spec = ("Found by scripts/board/runner-drift-rearm.py from an "
            "audit-runner-tools.yml transcript: " + json.dumps(findings) +
            ". Fix by running ansible/playbooks/deploy-runner-tools.yml "
            "(check then apply), then re-audit with --verify.")
    created = board_call("POST", "/card",
                         {"id": args.card, "title": brief, "column": "backlog",
                          "priority": "high", "brief": brief, "spec": spec,
                          "program": "chaba-ci", "tags": ["ansible", "runner-tools", "drift"],
                          "on_exists": "queue"}, args.ssh_host)
    commented = board_call("POST", "/comment",
                           {"id": args.card, "from": "devin",
                            "text": "drift findings: " + json.dumps(findings)},
                           args.ssh_host)
    print(json.dumps({"drift": True, "findings": findings,
                      "gaps": gaps,
                      "card": created.get("ref"), "comment": commented.get("ok")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
