#!/usr/bin/env python3
"""External dead-man switch for the gold-* job set on tony-dell.

Runs on idc03 (always-on). Every 30min, inside the YLG window
(Mon 06:00 - Sat 05:00 ICT, plus Mon <07:00 open grace), SSHes to
tony-dell and checks the same three state files the local
gold_report_watchdog watches:

  gold_tg_report_state.json  {last_ok}  — 30min forum reporter
  watch_state.json           {ts}       — intraday signal watcher
  my_gold_state.json         {ts}       — My-Gold-Portfolio page

Alerts Tony's Ada DM via ada-tg-relay :8911 (localhost on idc03) when:

  - tony-dell is unreachable — the failure the LOCAL watchdog can
    never report (it lives on the host it monitors)
  - any state file is missing or >75min stale

Alerts once per incident-set; re-arms on recovery or window close.
State: ~/.local/state/gold-ext-watchdog.json

Systemd: gold-ext-watchdog.timer every 30min (ssot.jobs.yml, host idc03).
"""
import json
import subprocess
import sys
import urllib.request
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

ICT = timezone(timedelta(hours=7))
REMOTE = "tony-dell"
STATE_DIR = Path.home() / ".local" / "state"
STATE = STATE_DIR / "gold-ext-watchdog.json"
REMOTE_FILES = [
    ("gold-report", "gold_tg_report_state.json", "last_ok"),
    ("gold-watch", "watch_state.json", "ts"),
    ("gold-my-page", "my_gold_state.json", "ts"),
]
STALE_MIN = 75          # ~2 missed 30-min runs + margin


def in_window(now):
    """YLG gold window: Mon 06:00 -> Sat 05:00 ICT."""
    wd, t = now.weekday(), now.time()
    if wd == 5:                      # Sat: open until 05:00
        return t < time(5, 0)
    if wd == 6:                      # Sun: closed
        return False
    if wd == 0 and t < time(6, 0):   # Mon before open
        return False
    return True                      # Mon 06:00+ .. Fri all day


def fetch_remote():
    """One ssh call: dump the three state files with name markers.
    Returns {name: parsed-json-or-None} or None when host unreachable."""
    # leading `echo` per section: state files have no trailing newline,
    # so a bare === marker would glue onto the previous JSON's last line
    script = "; ".join(
        f'echo; echo "==={n}"; cat ~/gold-eval/{f} 2>/dev/null || true'
        for n, f, _ in REMOTE_FILES)
    try:
        out = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
             REMOTE, script],
            capture_output=True, text=True, timeout=30)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    res = {}
    cur = None
    buf = []
    for line in out.stdout.splitlines():
        if line.startswith("==="):
            if cur:
                res[cur] = _try_json("\n".join(buf))
            cur, buf = line[3:].strip(), []
        else:
            buf.append(line)
    if cur:
        res[cur] = _try_json("\n".join(buf))
    return res


def _try_json(s):
    s = s.strip()
    if not s:
        return None
    try:
        return json.loads(s)
    except Exception:
        return None


def _age_min(ts_raw, now):
    if not ts_raw:
        return float("inf")
    try:
        ts = datetime.fromisoformat(str(ts_raw))
    except Exception:
        return float("inf")
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=ICT)
    return (now - ts).total_seconds() / 60


def send_dm(text):
    """Tony's Ada DM via ada-tg-relay :8911 — localhost on idc03."""
    payload = json.dumps({"text": text[:3500]}).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:8911/send", data=payload,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status < 400
    except Exception as e:
        print(f"dm send failed: {e}", file=sys.stderr)
        return False


def main():
    now = datetime.now(ICT)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    st = {}
    if STATE.exists():
        try:
            st = json.loads(STATE.read_text())
        except Exception:
            st = {}

    if not in_window(now):
        if st.get("alerted"):
            st["alerted"] = False    # re-arm for next window
            STATE.write_text(json.dumps(st))
        print(f"{now:%Y-%m-%d %H:%M} ICT closed (outside window)")
        return

    # open grace: GC=F reopens Sun 18:00 ET (~Mon 06:00 ICT) but watch/
    # report self-SKIP until a <3h-fresh bar prints and then need one
    # successful send — weekend-stale states would false-alert 07:00-08:00.
    if now.weekday() == 0 and now.time() < time(9, 0):
        STATE.write_text(json.dumps(st))
        print(f"{now:%Y-%m-%d %H:%M} ICT open-grace (Mon <09:00)")
        return

    remote = fetch_remote()
    if remote is None:
        sig = "tony-dell-unreachable"
        if st.get("alerted") != sig:
            send_dm(
                "GOLD OPS DEAD-MAN: cannot reach tony-dell via ssh — "
                "all gold-* jobs (watch/my-page/tg-report/lab) are down "
                "or the host is off. External check from idc03.")
            st["alerted"] = sig
            st["last_alert"] = now.isoformat()
            print(f"{now:%Y-%m-%d %H:%M} ICT ALERT {sig}")
        else:
            print(f"{now:%Y-%m-%d %H:%M} ICT still down "
                  f"({st.get('last_alert', '?')[:16]})")
        STATE.write_text(json.dumps(st))
        return

    silent = []
    for name, _f, key in REMOTE_FILES:
        doc = remote.get(name)
        age = _age_min(doc.get(key) if doc else None, now)
        if age > STALE_MIN:
            silent.append(f"{name}({age / 60:.1f}h)" if age != float("inf")
                          else f"{name}(missing)")

    if silent:
        sig = ",".join(s.split("(")[0] for s in silent)
        if st.get("alerted") != sig:
            send_dm(
                f"GOLD OPS DEAD-MAN: {', '.join(silent)} silent >75min "
                f"on tony-dell (ssh reachable — host is up, jobs are "
                f"not producing). Local watchdog may also be down; "
                f"check gold-* timers + ~/gold-eval/*.json.")
            st["alerted"] = sig
            st["last_alert"] = now.isoformat()
            print(f"{now:%Y-%m-%d %H:%M} ICT ALERT silent={sig}")
        else:
            print(f"{now:%Y-%m-%d %H:%M} ICT still silent "
                  f"({st.get('last_alert', '?')[:16]})")
    else:
        if st.get("alerted"):
            st["alerted"] = False    # recovered
            print(f"{now:%Y-%m-%d %H:%M} ICT recovered")
        print(f"{now:%Y-%m-%d %H:%M} ICT ok")

    STATE.write_text(json.dumps(st))


if __name__ == "__main__":
    main()
