#!/usr/bin/env python3
"""converge-check — scheduled ansible --check --diff digest -> per-host cards.

Phase 1 of OPS-1675 (detect -> fix loop, no auto-apply). Runs the safe,
idempotent converge playbooks with their *_apply var + ansible --check
--diff, per host, and files ONE digest card per host
(`converge-digest-<host>`) listing what would change plus the exact
apply command. Phase 2 (whitelisted auto-apply) is gated on a clean
digest period — this script never mutates: --check only.

Why this exists alongside config-drift-audit.py: the audit's report
mode verifies presence/state of known artifacts; --check --diff on the
apply path additionally catches CONTENT drift the stat checks can't
see (someone edits a codified file in place). wifi-profiles apply tasks
are nmcli command calls which can't preview under --check — its
DRIFT-AUDIT verdict still reports drift, diffs just won't show.

Secrets playbooks are deliberately NOT in CONVERGES: --diff would
render secret values into the card.

Card semantics mirror config-drift-audit.py: create in review on first
drift, comment only when the per-host signature changes, daily
still-drifting heartbeat, auto-close when the host is clean. Unreachable
(portable/asleep) hosts are skipped, never carded. State
~/.local/state/converge-check.json.

Env: BOARD_API/RUNNER_API override board-api, CHABA_REPO overrides repo
root, CONVERGE_STATE overrides the state file, ANSIBLE_PLAYBOOK overrides
the binary (default: PATH then /usr/bin — the tony-dell system ansible
is the canonical scheduled-job controller).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

REPO = Path(os.environ.get(
    "CHABA_REPO", Path.home() / "CascadeProjects/chaba")).expanduser()
ANSIBLE_DIR = REPO / "ansible"
STATE = Path(os.environ.get(
    "CONVERGE_STATE",
    Path.home() / ".local/state/converge-check.json")).expanduser()
BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
CARD_PREFIX = "converge-digest-"
ICT = timezone(timedelta(hours=7))

# (playbook, host, apply_var) — the SAFE_CONVERGE set: playbooks whose
# apply path is idempotent file/unit convergence. fleet-health has no
# apply var (read-only); secrets-converge excluded (diff leaks secrets);
# everything else is ops/remediation, not baseline converge.
CONVERGES = [
    ("playbooks/tony-macbook-net.yml", "tony-macbook",
     "tony_macbook_net_apply"),
    ("playbooks/tony-macbook-base.yml", "tony-macbook",
     "tony_macbook_base_apply"),
    ("playbooks/mn01-base.yml", "mn01", "mn01_base_apply"),
    ("playbooks/tony-omen-base.yml", "tony-omen", "tony_omen_base_apply"),
    ("playbooks/tony-omen-services.yml", "tony-omen",
     "tony_omen_services_apply"),
    ("playbooks/tony-dell-base.yml", "tony-dell", "tony_dell_base_apply"),
    ("playbooks/idc03-base.yml", "idc03", "idc03_base_apply"),
    ("playbooks/idc02-base.yml", "idc02", "idc02_base_apply"),
    ("playbooks/con01-base.yml", "con01", "con01_base_apply"),
    ("playbooks/wifi-profiles.yml", "tony-macbook", "wifi_apply"),
    ("playbooks/wifi-profiles.yml", "tony-dell", "wifi_apply"),
    ("playbooks/wifi-profiles.yml", "tony-omen", "wifi_apply"),
    ("playbooks/wifi-profiles.yml", "mn01", "wifi_apply"),
]

# OPS-1675 'uncodified manual change' class: diff paths inside these
# areas mean the converge would touch config that jobs don't render —
# flag for codify-or-revert review instead of blind apply.
MANUAL_PATTERNS = [
    (re.compile(r"\.service\.d/|\.timer\.d/|\.socket\.d/|\.path\.d/|\.d/"),
     "systemd drop-in dir — uncodified manual override possible; "
     "codify or revert"),
    (re.compile(r"/etc/NetworkManager/|\.nmconnection"),
     "NetworkManager config — verify codified vs manual"),
    (re.compile(r"wpa_supplicant|hostapd"),
     "wifi daemon config — verify codified vs manual"),
    (re.compile(r"\.config/secrets/|secrets.*\.env"),
     "secrets env — ansible diff is scrubbed ($REDACTED$); "
     "compare rendered vs live manually"),
]

DRIFT_RE = re.compile(r"DRIFT-AUDIT\s+playbook=(\S+)\s+host=(\S+)\s+"
                      r"drift=(yes|no)\s+detail=(.*)")
UNREACHABLE_RE = re.compile(r"UNREACHABLE!")
TASK_RE = re.compile(r"^TASK \[(.*)\][\s*]*$")
RESULT_RE = re.compile(
    r"^(changed|fatal|ok|skipping|unreachable|ignored|rescued): \[(\S+)\]")
DIFF_PATH_RE = re.compile(r"^(?:--- |\+\+\+ )(\S+)")

ANSIBLE_PLAYBOOK = (os.environ.get("ANSIBLE_PLAYBOOK")
                    or shutil.which("ansible-playbook")
                    or "/usr/bin/ansible-playbook")


def fix_command(playbook: str, host: str, var: str) -> str:
    """Canonical apply command — via scripts/ansible-run.sh (OPS-1676)."""
    return (f"cd ~/CascadeProjects/chaba && scripts/ansible-run.sh "
            f"playbooks/{playbook} --limit {host} -e {var}=true")


def manual_tag(text: str) -> str:
    for rx, tag in MANUAL_PATTERNS:
        if rx.search(text):
            return f" [{tag}]"
    return ""


def parse_changes(out: str, host: str) -> list[dict]:
    """Extract changed tasks + their --diff hunks from ansible output.

    Output is split on TASK headers; within a block, diff segments are
    the col-0 ---/+++/@@/-/+/space runs that precede result lines.
    Single-host runs so every result belongs to `host`.
    """
    changes = []
    lines = out.splitlines()
    i = 0
    while i < len(lines):
        m = TASK_RE.match(lines[i])
        if not m:
            i += 1
            continue
        task = m.group(1)
        j = i + 1
        block = []
        while j < len(lines) and not TASK_RE.match(lines[j]):
            block.append(lines[j])
            j += 1
        if not any(l.startswith(f"changed: [{host}]") for l in block):
            i = j
            continue
        # collect diff segments: a segment starts at '--- ' and runs
        # until a result line or a non-diff col-0 line that isn't part
        # of a hunk. Keep it simple: gather all lines from each '--- '
        # to the next result/ok/changed/skipping line.
        diffs = []
        k = 0
        while k < len(block):
            if block[k].startswith("--- "):
                seg = []
                while (k < len(block)
                       and not RESULT_RE.match(block[k])
                       and not TASK_RE.match(block[k])):
                    if (block[k].startswith(("--- ", "+++ ", "@@",
                                             "\\ ", "-", "+", " ", "\t"))
                            or seg):
                        seg.append(block[k])
                    k += 1
                if seg:
                    diffs.append("\n".join(seg[:60]))
            else:
                k += 1
        changes.append({"task": task, "diffs": diffs[:4]})
        i = j
    return changes


def run_check(playbook: str, host: str, var: str) -> dict:
    """One ansible-playbook --check --diff apply-path run."""
    pb_name = Path(playbook).name
    cmd = [ANSIBLE_PLAYBOOK, "-i", "inventory/hosts.yml", playbook,
           "--limit", host, "-e", f"{var}=true", "--check", "--diff"]
    try:
        proc = subprocess.run(
            cmd, cwd=str(ANSIBLE_DIR), capture_output=True, text=True,
            timeout=420)
    except FileNotFoundError:
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": f"{ANSIBLE_PLAYBOOK} not found"}
    except subprocess.TimeoutExpired:
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": f"{ANSIBLE_PLAYBOOK} timed out (>420s)"}

    out = proc.stdout + proc.stderr
    verdicts = DRIFT_RE.findall(out)
    verdict_drift = verdicts[-1][2] if verdicts else None
    verdict_detail = (verdicts[-1][3].rstrip().rstrip('"')
                      if verdicts else "")
    verdict_detail = verdict_detail.replace("$REDACTED$", "…")
    changes = parse_changes(out, host)

    if UNREACHABLE_RE.search(out) and not verdicts and not changes:
        return {"playbook": pb_name, "host": host, "status": "unreachable",
                "detail": "host did not answer"}
    if proc.returncode != 0:
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": f"playbook rc={proc.returncode} (see journal)"}
    if verdict_drift is None and not changes:
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": "no DRIFT-AUDIT verdict and no check-diff"}

    drift = verdict_drift == "yes" or bool(changes)
    detail = verdict_detail or "in sync"
    if changes and verdict_drift != "yes":
        detail += (" [+check-diff drift: report-mode verdict clean — "
                   "content drift the stat checks don't cover]")
    return {"playbook": pb_name, "host": host, "apply_var": var,
            "status": "drift" if drift else "clean",
            "verdict": verdict_drift, "detail": detail,
            "changes": changes}


# ------------------------------------------------------------ board-api
def api(path: str, body: dict | None = None, timeout: int = 30):
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url, headers={
                "User-Agent": "converge-check/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "converge-check/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try:
                return r.status, json.loads(r.read() or b"{}"), ""
            except Exception:
                return r.status, {}, ""
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return e.code, payload, str(payload.get("error") or e)
    except Exception as e:
        return 0, None, f"{type(e).__name__}: {e}"


def card_state(card_id: str) -> str:
    st, payload, _ = api(f"/card/{card_id}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    col = (payload.get("card") or {}).get("column") or "backlog"
    return "done" if col == "done" else "open"


def post(path: str, body: dict) -> tuple[bool, str]:
    # board-api write lock saturates transiently (kanban-commit races) —
    # retry briefly rather than dropping the day's alert.
    msg = ""
    for attempt in range(4):
        st, payload, err = api(path, body)
        if st == 200 and isinstance(payload, dict) and payload.get("ok"):
            return True, str(payload.get("message") or "")
        msg = f"http {st}: {err or payload}"
        if "lock saturated" not in msg and "503" not in msg:
            break
        time.sleep(5 * (attempt + 1))
    return False, msg


def comment(card_id: str, text: str) -> bool:
    ok, msg = post("/comment", {"id": card_id, "from": "chaba",
                                "text": text[:3900]})
    if not ok:
        sys.stderr.write(f"converge-check: comment failed: {msg}\n")
    return ok


def ensure_card(host: str, items: list[dict]) -> bool:
    """Create or reopen the per-host digest card. True when known-open."""
    card_id = f"{CARD_PREFIX}{host}"
    exists = card_state(card_id)
    names = "; ".join(v["playbook"] for v in items)[:300]
    if exists == "missing":
        body = {
            "id": card_id,
            "title": f"Ansible converge digest — {host} drift "
                     f"(--check --diff)",
            "column": "review",
            "review_kind": "triage",
            "program": "chaba-ci",
            "priority": "medium",
            "tags": ["ops", "ansible", "converge", "digest", host],
            "brief": ("Scheduled converge-check (scripts/ops/"
                      "converge-check.py, OPS-1675 phase 1) ran the safe "
                      "converge playbooks with --check --diff and found "
                      "pending changes. Each comment lists the playbook, "
                      "the would-change tasks, diff excerpts and the "
                      "exact apply command. No auto-apply — apply is a "
                      "human/agent decision; the card auto-closes when "
                      "the host converges."),
            "note": (f"{len(items)} converging playbook(s) pending on "
                     f"{host}: {names}. Generated by converge-check — "
                     f"do not dispatch."),
            "help": ("Reproduce: " + fix_command(
                items[0]["playbook"], host, items[0]["apply_var"])
                .replace(" -e ", " --check --diff -e ")
                + " (drop --check --diff to apply). Playbooks under "
                "ansible/playbooks/."),
            "text": "auto-card from converge-check",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok or "already exists" in msg:
            return True
        sys.stderr.write(f"converge-check: card create failed: {msg}\n")
        return False
    if exists == "done":
        ok, msg = post("/action", {"id": card_id, "do": "move",
                                   "column": "review", "from": "chaba"})
        if ok:
            comment(card_id,
                    f"[converge-check] drift reappeared on {host} — "
                    f"card reopened. {names}")
            return True
        sys.stderr.write(f"converge-check: reopen failed: {msg}\n")
        return False
    return exists == "open"


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save_state(st: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(st, indent=1))
    except Exception as e:
        sys.stderr.write(f"converge-check: state write failed: {e}\n")


def digest_comment(host: str, items: list[dict], ts: str) -> str:
    lines = [f"[converge-check {ts}] {host} — "
             f"{len(items)} playbook(s) would change:"]
    for v in items:
        lines.append(f"- {v['playbook']}: {v['status']} — {v['detail']}")
        for ch in v.get("changes", []):
            blob = ch["task"] + "\n" + "\n".join(ch["diffs"])
            m = next((t for rx, t in MANUAL_PATTERNS if rx.search(blob)), "")
            tag = f" [{m}]" if m else ""
            lines.append(f"    would change: {ch['task']}{tag}")
            for d in ch["diffs"][:2]:
                for dl in d.splitlines()[:25]:
                    lines.append(f"      {dl[:160]}")
                lines.append("      …")
        lines.append(f"    fix: {fix_command(v['playbook'], host, v['apply_var'])}")
    text = "\n".join(lines)
    return text[:3800]


def main() -> int:
    ts = datetime.now(ICT).strftime("%Y-%m-%d %H:%M")
    runs = [(pb, host, var, run_check(pb, host, var))
            for pb, host, var in CONVERGES]
    hosts: dict[str, list[dict]] = {}
    for pb, host, var, v in runs:
        v["apply_var"] = var
        hosts.setdefault(host, []).append(v)

    done = [v for _, _, _, v in runs
            if v["status"] != "error" or "not found" not in v["detail"]]
    if not done:
        sys.stderr.write("converge-check: no checks completed\n")
        return 1

    st = load_state()
    hstate = st.setdefault("hosts", {})

    print(f"converge-check {ts}: {len(runs)} checks")
    for _, host, _, v in runs:
        nchg = len(v.get("changes", []))
        print(f"  {v['status']:>11}  {v['playbook']}@{host}"
              f"  changes={nchg}  {v['detail'][:100]}")

    for host, items in sorted(hosts.items()):
        actionable = [v for v in items if v["status"] in ("drift", "error")]
        skipped = [v for v in items if v["status"] == "unreachable"]
        card_id = f"{CARD_PREFIX}{host}"
        hs = hstate.setdefault(host, {})

        if not actionable:
            if skipped:
                print(f"  {host}: all reachable checks clean "
                      f"({len(skipped)} unreachable — portable host)")
            if card_state(card_id) == "open":
                comment(card_id,
                        f"[converge-check {ts}] {host} converged — "
                        f"all --check --diff runs clean. Closing.")
                ok, msg = post("/action", {"id": card_id, "do": "close",
                                           "from": "chaba"})
                if not ok:
                    sys.stderr.write(
                        f"converge-check: close {card_id} failed: {msg}\n")
            hs["signature"] = ""
            hs["last_comment"] = ""
            continue

        sig = "|".join(sorted(
            f"{v['playbook']}:{v['status']}:{v['detail']}:"
            f"{','.join(c['task'] for c in v.get('changes', []))}"
            for v in actionable))
        card_ok = ensure_card(host, actionable)
        if not card_ok:
            continue
        if sig != hs.get("signature", ""):
            comment(card_id, digest_comment(host, actionable, ts))
            hs["signature"] = sig
            hs["last_comment"] = ts
        else:
            today = datetime.now(ICT).strftime("%Y-%m-%d")
            if hs.get("last_comment", "")[:10] != today:
                comment(card_id,
                        f"[converge-check {ts}] {host} still has "
                        f"{len(actionable)} pending converge item(s) — "
                        f"unchanged.")
                hs["last_comment"] = ts

    st["last_run"] = ts
    save_state(st)
    return 0


if __name__ == "__main__":
    sys.exit(main())
