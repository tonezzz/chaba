#!/usr/bin/env python3
"""stray-process-reaper — flag (and optionally kill) runaway opencode-pty children.

2026-12-27 idc02 load triage: load avg 7.97 on 4 cores, CPU PSI some avg10 74%.
An OpenChamber chat shell (child of an `opencode-pty daemon`, session from
Dec 14) ran `glob.glob('/home/tony/**/SET50_100_H1_2005.xls', recursive=True)`
for 10h47m at ~82% CPU, walking the whole home tree (containers/models/caches)
forever. The chat was long gone and nothing reaped it.

Rules (both scoped to descendants of an opencode-pty daemon):
  1. long-pty-child      lifetime >= MAX_AGE_S (default 3600) AND
                         lifetime-averaged CPU >= MIN_CPU_PCT (default 50%
                         of one core).
  2. recursive-home-scan cmdline carries a recursive /home scan
                         (`glob.glob(` + `recursive=True` + `/home/`, or
                         `find /home/`) AND lifetime >= SCAN_AGE_S
                         (default 600). Catches the wrapper `bash -c` that
                         carries the heredoc when the python reads stdin.

Default is report-only + deduped board-api /inbox alert (never kills).
Pass --apply to SIGTERM (SIGKILL after --grace seconds) flagged processes,
deepest-first so a child stops before its wrapper shell. --apply-min-age
(e.g. 4h) gates termination by age: younger findings still alert but are
left alone (2026-12-27 follow-up: only auto-kill strays older than 4h).

Exit 0 on a completed check (findings ride the inbox; --no-alert with
findings exits 1, matching embed-upstream-watch); nonzero only when an
alert failed to file or an --apply kill failed.

Job: ssot.jobs.yml `stray-process-reaper` (idc02, every 15m).
"""
import argparse
import json
import os
import signal
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
STATE = Path(os.environ.get(
    "STRAY_REAPER_STATE", HOME / ".local/state/stray-process-reaper.json"))
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
MAX_AGE_S = int(os.environ.get("STRAY_REAPER_MAX_AGE_S", "3600"))
MIN_CPU_PCT = float(os.environ.get("STRAY_REAPER_MIN_CPU_PCT", "50"))
SCAN_AGE_S = int(os.environ.get("STRAY_REAPER_SCAN_AGE_S", "600"))
ALERT_REPEAT_H = float(os.environ.get("STRAY_REAPER_ALERT_REPEAT_H", "6"))
LABEL = "Stray runaway opencode-pty process"
TAGS = ["ops", "monitor", "stray-process", "stray-process-reaper", "idc02"]


def now_utc():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.isoformat()


def parse_ts(s):
    try:
        return datetime.fromisoformat(s)
    except Exception:
        return None


def load_state():
    try:
        st = json.loads(STATE.read_text())
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st))
    tmp.replace(STATE)


def _cmdline(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except OSError:
        return ""


def _stat_fields(pid):
    """Return (ppid, utime+stime ticks, starttime ticks) or None."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            tail = f.read().rsplit(b")", 1)[1].split()
        return int(tail[1]), int(tail[11]) + int(tail[12]), int(tail[19])
    except (OSError, IndexError, ValueError):
        return None


def _proc_table():
    """{pid: {'ppid', 'cpu_ticks', 'start_ticks', 'cmd'}} for live procs."""
    table = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        sf = _stat_fields(pid)
        if not sf:
            continue
        ppid, ticks, start = sf
        table[pid] = {"ppid": ppid, "ticks": ticks, "start": start,
                      "cmd": _cmdline(pid)}
    return table


def _descendants(table, roots):
    children = {}
    for pid, info in table.items():
        children.setdefault(info["ppid"], []).append(pid)
    out = {}
    stack = [(r, 1) for r in roots]
    seen = set()
    while stack:
        pid, depth = stack.pop()
        if pid in seen:
            continue
        seen.add(pid)
        for c in children.get(pid, []):
            stack.append((c, depth + 1))
            out[c] = depth
    return out


def _is_pty_daemon(cmd):
    return "opencode-pty" in cmd and "daemon" in cmd


def _recursive_home_scan(cmd):
    if "find /home/" in cmd:
        return True
    return ("glob.glob(" in cmd and "recursive=True" in cmd
            and "/home/" in cmd)


def scan(now=None):
    """Return [(pid, ppid, age_s, cpu_pct, rule, depth, cmd)] findings."""
    now = now or time.time()
    hz = os.sysconf("SC_CLK_TCK")
    table = _proc_table()
    roots = [pid for pid, info in table.items()
             if _is_pty_daemon(info["cmd"])]
    if not roots:
        return []
    desc = _descendants(table, roots)
    findings = []
    for pid, depth in desc.items():
        info = table.get(pid)
        if not info:
            continue
        age = now - info["start"] / hz
        elapsed_cpu = info["ticks"] / hz
        cpu_pct = (100.0 * elapsed_cpu / age) if age > 0 else 0.0
        cmd = info["cmd"]
        rule = None
        if _recursive_home_scan(cmd) and age >= SCAN_AGE_S:
            rule = "recursive-home-scan"
        elif age >= MAX_AGE_S and cpu_pct >= MIN_CPU_PCT:
            rule = "long-pty-child"
        if rule:
            findings.append((pid, info["ppid"], int(age), cpu_pct, rule,
                             depth, cmd[:180]))
    # deepest first so children are signalled before the wrapper bash
    findings.sort(key=lambda x: (-x[5], x[0]))
    return findings


def file_inbox(text, priority="high"):
    body = {"text": text[:900], "label": LABEL, "priority": priority,
            "tags": TAGS, "owner": "tony"}
    try:
        req = urllib.request.Request(
            f"{BOARD_API}/inbox", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as e:
        sys.stderr.write(f"stray-process-reaper: inbox post failed: {e}\n")
        return False


def recently_alerted(st, cond):
    try:
        at = parse_ts((st.get("alerts") or {}).get(cond, ""))
        return bool(at) and (
            now_utc() - at).total_seconds() < ALERT_REPEAT_H * 3600
    except Exception:
        return False


def parse_duration(value):
    """'4h' / '90m' / '30s' / '3600' -> seconds (int)."""
    s = str(value).strip().lower()
    if not s:
        return 0
    mult = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    if s[-1] in mult:
        return int(float(s[:-1]) * mult[s[-1]])
    return int(float(s))


def apply_targets(findings, min_age_s):
    """(eligible, held) split for --apply --apply-min-age."""
    min_age_s = int(min_age_s or 0)
    eligible = [f for f in findings if f[2] >= min_age_s]
    held = [f for f in findings if f[2] < min_age_s]
    return eligible, held


def apply_kills(findings, grace):
    """SIGTERM flagged pids (deepest-first), SIGKILL survivors. Returns ok."""
    ok = True
    pids = [f[0] for f in findings]
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
            print(f"terminated pid={pid}")
        except ProcessLookupError:
            print(f"gone pid={pid}")
        except PermissionError as e:
            print(f"kill FAILED pid={pid}: {e}", file=sys.stderr)
            ok = False
    deadline = time.time() + grace
    while time.time() < deadline and any(
            os.path.exists(f"/proc/{p}") for p in pids):
        time.sleep(0.5)
    for pid in pids:
        if os.path.exists(f"/proc/{pid}"):
            try:
                os.kill(pid, signal.SIGKILL)
                print(f"killed pid={pid} (SIGKILL after {grace}s)")
            except ProcessLookupError:
                pass
            except PermissionError as e:
                print(f"SIGKILL FAILED pid={pid}: {e}", file=sys.stderr)
                ok = False
    return ok


def main():
    global STATE, BOARD_API
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="SIGTERM/SIGKILL flagged processes (default: report only)")
    ap.add_argument("--apply-min-age", default="0",
                    help="with --apply, only terminate findings at least this "
                         "old (e.g. 4h; default 0 = all flagged)")
    ap.add_argument("--no-alert", action="store_true",
                    help="do not post to board-api /inbox (exit 1 on findings)")
    ap.add_argument("--grace", type=int, default=10)
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--board-api", default=BOARD_API)
    args = ap.parse_args()
    STATE = Path(args.state)
    BOARD_API = args.board_api.rstrip("/")

    st = load_state()
    findings = scan()
    if not findings:
        alerts = st.get("alerts") or {}
        for cond in list(alerts):
            alerts.pop(cond, None)
            print(f"recovered (silent): {cond}")
        st["alerts"] = alerts
        save_state(st)
        print("stray-process-reaper: clean — no runaway opencode-pty children")
        return 0

    min_age_s = parse_duration(args.apply_min_age)
    eligible, held = apply_targets(findings, min_age_s) if args.apply else (
        [], findings)
    eligible_pids = {f[0] for f in eligible}

    by_rule = {}
    for pid, ppid, age, cpu, rule, depth, cmd in findings:
        status = ("terminate" if pid in eligible_pids
                  else f"held(age<{min_age_s}s)" if args.apply else "report")
        print(f"FLAG rule={rule} pid={pid} ppid={ppid} age={age}s "
              f"cpu={cpu:.1f}% depth={depth} action={status} cmd={cmd!r}")
        suffix = (" [terminated]" if pid in eligible_pids
                  else f" [held: age<{min_age_s}s]" if args.apply else "")
        by_rule.setdefault(rule, []).append(
            f"pid={pid} ppid={ppid} age={age}s cpu={cpu:.1f}% cmd={cmd[:120]}"
            + suffix)

    rc = 0
    if args.apply:
        if eligible:
            if not apply_kills(eligible, args.grace):
                rc = 1
        else:
            print(f"nothing old enough to terminate (apply-min-age={min_age_s}s)")
        if held:
            print(f"{len(held)} finding(s) younger than apply-min-age="
                  f"{min_age_s}s held for review; findings ride the inbox")
    else:
        print("report-only (pass --apply to terminate); findings ride the inbox")

    alerts = st.setdefault("alerts", {})
    for rule, lines in by_rule.items():
        n_held = sum(1 for f in held if f[4] == rule)
        n_term = sum(1 for f in findings
                     if f[4] == rule and f[0] in eligible_pids)
        if args.apply and n_term:
            action = (f"terminated {n_term} by --apply"
                      + (f"; {n_held} younger than {min_age_s}s held"
                         if n_held else ""))
        elif args.apply:
            action = f"held — younger than apply-min-age {min_age_s}s"
        else:
            action = ("run `ansible-playbook playbooks/runner-host-hygiene.yml "
                      "--limit idc02 -e hygiene_stray_reap_approved=true` to kill")
        text = (f"stray-process-reaper on {os.uname().nodename}: {len(lines)} "
                f"runaway opencode-pty child(ren) [{rule}] — "
                + " | ".join(lines[:4]) + f" — {action}")
        if args.no_alert:
            if not args.apply:
                rc = 1
            print(f"ALERT {rule}: {text}")
            continue
        if recently_alerted(st, rule):
            print(f"alert muted (deduped): {rule}")
            continue
        if file_inbox(text, "high"):
            alerts[rule] = iso(now_utc())
            print(f"alert filed: {rule}")
        else:
            rc = 1
            print(f"alert FAILED to file: {rule}", file=sys.stderr)

    active = set(by_rule)
    for cond in list(alerts):
        if cond not in active:
            alerts.pop(cond, None)
            print(f"recovered (silent): {cond}")
    save_state(st)
    return rc


if __name__ == "__main__":
    sys.exit(main())
