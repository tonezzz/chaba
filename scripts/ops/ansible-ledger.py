#!/usr/bin/env python3
"""ansible-ledger — uniform JSONL run ledger for scripts/ansible-run.sh.

OPS-1680 phase C: every ansible-run.sh invocation appends one record to
$ANSIBLE_LEDGER (default ~/.local/state/chaba/ansible-runs.jsonl) so
agent/ad-hoc ansible runs carry a dispatch-grade audit trail:

  {ts, host, user, bin, mode, playbook, limit, check, apply, card_id,
   extra_keys, rc, dur_s, git_rev}

Sanitization contract: -e/--extra-vars VALUES are never recorded — only
key names. Traceability var VALUES are recorded (a card ref, not a
secret): any extra-var key matching (^|_)card_(id|ref)$ — card_id,
card_ref, *_card_id, *_card_ref (immich_upgrade_card_id, cost_card_ref,
...) — populates meta.card_id, first match wins, per
var_contract.gated_apply's "card_id or card_ref" alias. The
`apply` flag is true when any extra var whose name ends in _apply or
_approved is set truthy (secrets_apply, unit_lifecycle_apply,
ocb_change_approved, ...).

Gated applies (apply=true AND card_id present AND not --check) additionally
post a best-effort board-api comment to that card — the run becomes visible
in card comms without anyone reading the JSONL. Board unreachable never
fails the record; ANSIBLE_LEDGER_BOARD=0 disables comments entirely.
ANSIBLE_LEDGER=off disables recording.

Direct `ansible-playbook` calls (scheduled jobs on tony-dell, e.g.
config-drift-audit.py / converge-check.py) bypass this wrapper by design —
they carry their own state files and digest cards. This ledger covers the
ansible-run.sh door: agent sessions and ad-hoc runs.

Usage:
  ansible-ledger.py record --bin B --rc N --dur S [--cwd D] -- ARGS...
  ansible-ledger.py tail [-n 20]

Env: ANSIBLE_LEDGER, ANSIBLE_LEDGER_BOARD, BOARD_API/RUNNER_API,
     CHABA_REPO.
"""
import argparse
import fcntl
import json
import os
import re
import socket
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(os.environ.get(
    "CHABA_REPO",
    Path(__file__).resolve().parents[2])).expanduser()
LEDGER = Path(os.environ.get(
    "ANSIBLE_LEDGER",
    Path.home() / ".local/state/chaba/ansible-runs.jsonl")).expanduser()
BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")

TRUTHY = {"1", "true", "yes", "on"}
APPLY_RE = re.compile(r"(_apply|_approved)$", re.IGNORECASE)
# Traceability vars per var_contract.gated_apply: literal card_id/card_ref
# plus playbook-namespaced aliases (*_card_id, *_card_ref). First match wins.
CARD_TRACE_RE = re.compile(r"(^|_)card_(id|ref)$")


def _git_rev() -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10).stdout.strip() or "?"
    except Exception:
        return "?"


def _parse_extra_vars(spec: str) -> tuple[dict, dict]:
    """Return ({key: '<redacted>'}, meta) for one -e value.

    meta carries card_id and apply when detectable. Values are never kept.
    """
    keys: dict = {}
    meta: dict = {}
    spec = spec.strip()
    if not spec:
        return keys, meta
    if spec.startswith("@"):
        keys["@file"] = "<file>"
        return keys, meta
    if spec.startswith("{"):
        try:
            obj = json.loads(spec)
        except Exception:
            keys["<unparsed>"] = "<redacted>"
            return keys, meta
        if isinstance(obj, dict):
            for k, v in obj.items():
                _note_var(str(k), v, keys, meta)
        return keys, meta
    # ansible -e accepts k=v pairs; comma-split only (never whitespace —
    # values may contain spaces and only key NAMES are kept anyway).
    for part in spec.split(","):
        if not part:
            continue
        k, _, v = part.partition("=")
        _note_var(k, v if _ else True, keys, meta)
    return keys, meta


def _note_var(key: str, value, keys: dict, meta: dict) -> None:
    keys[key] = "<redacted>"
    if CARD_TRACE_RE.search(key) and value not in (True, None, ""):
        meta.setdefault("card_id", str(value))
    if APPLY_RE.search(key):
        truthy = value is True or str(value).strip().lower() in TRUTHY
        if truthy:
            meta["apply"] = True


def _sanitize_args(argv: list[str]) -> dict:
    """Extract ledger fields from raw ansible-run.sh argv."""
    out = {"playbook": None, "limit": None, "check": False,
           "extra_keys": {}, "card_id": None, "apply": False}
    i = 0
    # Flags that consume the NEXT argv as a value — skip both so a value
    # like inventory/hosts.yml is never mistaken for the playbook.
    takes_value = {"-i", "--inventory", "--user", "--vault-password-file",
                   "--private-key", "--vault-id", "--module-path", "-M",
                   "--forks", "-f", "--tags", "-t", "--skip-tags",
                   "--connection", "-c", "--become-user", "--timeout"}
    while i < len(argv):
        a = argv[i]
        if a in takes_value and i + 1 < len(argv):
            i += 2
            continue
        if a in ("--check", "-C"):
            out["check"] = True
        elif a in ("--diff", "--syntax-check"):
            pass
        elif a in ("-e", "--extra-vars") and i + 1 < len(argv):
            keys, meta = _parse_extra_vars(argv[i + 1])
            out["extra_keys"].update(keys)
            out["card_id"] = out["card_id"] or meta.get("card_id")
            out["apply"] = out["apply"] or meta.get("apply", False)
            i += 1
        elif a.startswith("--extra-vars="):
            keys, meta = _parse_extra_vars(a.split("=", 1)[1])
            out["extra_keys"].update(keys)
            out["card_id"] = out["card_id"] or meta.get("card_id")
            out["apply"] = out["apply"] or meta.get("apply", False)
        elif a.startswith("-e") and len(a) > 2:
            keys, meta = _parse_extra_vars(a[2:])
            out["extra_keys"].update(keys)
            out["card_id"] = out["card_id"] or meta.get("card_id")
            out["apply"] = out["apply"] or meta.get("apply", False)
        elif a in ("-l", "--limit") and i + 1 < len(argv):
            out["limit"] = argv[i + 1]
            i += 1
        elif a.startswith("--limit="):
            out["limit"] = a.split("=", 1)[1]
        elif (not a.startswith("-") and out["playbook"] is None
              and re.search(r"\.ya?ml$", a)):
            out["playbook"] = a
        i += 1
    return out


def _mode(bin_name: str, playbook: str | None) -> str:
    if bin_name == "ansible":
        return "adhoc"
    if bin_name == "ansible-playbook" or playbook:
        return "playbook"
    return "tool"


def _board_comment(card_id: str, rec: dict) -> bool:
    """Best-effort board-api comment; returns True when posted."""
    if os.environ.get("ANSIBLE_LEDGER_BOARD", "1") in ("0", "false", "no"):
        return False
    text = (
        f"ansible-run {rec['mode']} {rec.get('playbook') or rec['bin']} "
        f"limit={rec.get('limit') or '—'} apply={rec['apply']} "
        f"check={rec['check']} rc={rec['rc']} dur={rec['dur_s']}s "
        f"git={rec['git_rev']} host={rec['host']} user={rec['user']} "
        f"ledger=~/.local/state/chaba/ansible-runs.jsonl")
    body = json.dumps({"id": card_id, "from": "chaba",
                       "text": text}).encode()
    try:
        req = urllib.request.Request(
            f"{BOARD_API}/comment", data=body,
            headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=25).read()
        return True
    except Exception:
        return False  # audit trail must never break the run it records


def cmd_record(args: argparse.Namespace) -> int:
    if os.environ.get("ANSIBLE_LEDGER", "").lower() in ("off", "none", "0"):
        return 0
    san = _sanitize_args(args.rest)
    rec = {
        "ts": datetime.now(timezone.utc).astimezone().isoformat(
            timespec="seconds"),
        "host": socket.gethostname(),
        "user": os.environ.get("SUDO_USER") or os.environ.get("USER") or "?",
        "bin": args.bin,
        "mode": _mode(args.bin, san["playbook"]),
        "playbook": san["playbook"],
        "limit": san["limit"],
        "check": san["check"],
        "apply": san["apply"],
        "card_id": san["card_id"],
        "extra_keys": san["extra_keys"],
        "rc": args.rc,
        "dur_s": args.dur,
        "git_rev": _git_rev(),
        "cwd": args.cwd,
    }
    # --check runs are plan previews, not applies — never notify the board.
    if rec["apply"] and rec["card_id"] and not rec["check"]:
        rec["board_notified"] = _board_comment(rec["card_id"], rec)
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(rec, sort_keys=True) + "\n"
    with open(LEDGER, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(line)
        fcntl.flock(f, fcntl.LOCK_UN)
    _job_emit(rec)
    return 0


def _job_emit(rec: dict) -> None:
    """Unified run-metadata bridge (job-run-metadata-unified-sink): every
    ansible-run.sh invocation also lands in the shared job-runs series
    (%h/var/chaba/reports/job-runs.jsonl + MDDB job-runs) so ansible runs
    are queryable next to ssot.jobs runs. Best-effort — a missing or
    failing job-emit never breaks the ledger record."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "job_emit", Path(__file__).resolve().parent / "job-emit.py")
        je = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(je)
        playbook = rec.get("playbook") or rec.get("bin") or "unknown"
        env = {
            "kind": "ansible-run",
            "job_id": f"ansible:{playbook}",
            "host": rec.get("host"),
            "unit": None,
            "ts_start": None,
            "ts_end": rec.get("ts"),
            "duration_s": rec.get("dur_s"),
            "rc": rec.get("rc"),
            "service_result": ("apply" if rec.get("apply")
                               else "check" if rec.get("check")
                               else "run"),
            "exit_code": None, "exit_status": None,
            "invocation_id": None,
            "metrics": {
                "playbook": rec.get("playbook"),
                "mode": rec.get("mode"),
                "limit": rec.get("limit"),
                "check": rec.get("check"),
                "apply": rec.get("apply"),
                "card_id": rec.get("card_id"),
                "git_rev": rec.get("git_rev"),
            },
        }
        je.emit(env)
    except Exception:
        pass


def cmd_tail(args: argparse.Namespace) -> int:
    if not LEDGER.exists():
        print(f"(no ledger yet: {LEDGER})")
        return 0
    lines = LEDGER.read_text().splitlines()[-args.n:]
    for line in lines:
        try:
            rec = json.loads(line)
            print(f"{rec.get('ts','?')} {rec.get('host','?')} "
                  f"{rec.get('mode')} {rec.get('playbook') or rec.get('bin')} "
                  f"limit={rec.get('limit')} apply={rec.get('apply')} "
                  f"rc={rec.get('rc')} card={rec.get('card_id')}")
        except Exception:
            print(line[:200])
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--bin", required=True)
    r.add_argument("--rc", type=int, required=True)
    r.add_argument("--dur", type=int, required=True)
    r.add_argument("--cwd", default="")
    r.add_argument("rest", nargs=argparse.REMAINDER)
    r.set_defaults(fn=cmd_record)
    t = sub.add_parser("tail")
    t.add_argument("-n", type=int, default=20)
    t.set_defaults(fn=cmd_tail)
    args = p.parse_args()
    # argparse.REMAINDER keeps a leading '--' if present; strip it.
    if getattr(args, "rest", None) and args.rest[0] == "--":
        args.rest = args.rest[1:]
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
