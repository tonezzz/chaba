#!/usr/bin/env python3
"""Dead-man switch for gold_tg_report.py — alerts Tony's DM when the
30-min DevNestHA gold report stops during the trading window.

The reporter writes ~/gold-eval/gold_tg_report_state.json {last_ok} only
after a successful /send. This watchdog runs every 30min (offset :07/:37)
and, inside the YLG window (Mon 06:00 - Sat 05:00 ICT), alerts via
ada-tg-relay :8911 (Tony's DM — independent of the devnest relay) if the
last successful report is older than STALE_MIN. Alerts once per incident;
re-arms when reports resume or the window closes.

Systemd: gold-report-watchdog.timer every 30min (was cron 7,37 * * * *).
State: ~/gold-eval/gold_watchdog_state.json
"""
import json
import subprocess
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

ICT = timezone(timedelta(hours=7))
HOME = Path.home() / "gold-eval"
REPORT_STATE = HOME / "gold_tg_report_state.json"
WD_STATE = HOME / "gold_watchdog_state.json"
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


def send_dm(text):
    """POST to ada-tg-relay /send on idc03 loopback via ssh (Tony DM)."""
    payload = json.dumps({"text": text[:3500]})
    try:
        subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
             "idc03", "curl -s -m 8 -X POST http://127.0.0.1:8911/send "
             "-H 'Content-Type: application/json' --data-binary @-"],
            input=payload, text=True, timeout=20,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception as e:
        print(f"dm send failed: {e}", file=sys.stderr)
        return False


def main():
    now = datetime.now(ICT)
    st = {}
    if WD_STATE.exists():
        try:
            st = json.loads(WD_STATE.read_text())
        except Exception:
            st = {}

    if not in_window(now):
        if st.get("alerted"):
            st["alerted"] = False    # re-arm for next window
        WD_STATE.write_text(json.dumps(st))
        print(f"{now:%Y-%m-%d %H:%M} ICT closed (outside window)")
        return

    last_ok = None
    if REPORT_STATE.exists():
        try:
            last_ok = datetime.fromisoformat(
                json.loads(REPORT_STATE.read_text()).get("last_ok", ""))
        except Exception:
            last_ok = None
    age_min = ((now - last_ok).total_seconds() / 60
               if last_ok else float("inf"))

    if age_min > STALE_MIN:
        if not st.get("alerted"):
            last_txt = (f"last ok {last_ok:%Y-%m-%d %H:%M} ICT"
                        if last_ok else "no successful report on record")
            send_dm(
                f"GOLD REPORT silent — {last_txt}; expected every 30min "
                f"in-window. Check ~/gold-eval/gold_tg_report.log on "
                f"tony-dell (cron */30).")
            st["alerted"] = True
            st["last_alert"] = now.isoformat()
            print(f"{now:%Y-%m-%d %H:%M} ICT ALERT age={age_min:.0f}min")
        else:
            print(f"{now:%Y-%m-%d %H:%M} ICT still silent "
                  f"(alerted {st.get('last_alert','?')[:16]})")
    else:
        if st.get("alerted"):
            st["alerted"] = False    # recovered
            print(f"{now:%Y-%m-%d %H:%M} ICT recovered")
        print(f"{now:%Y-%m-%d %H:%M} ICT ok age={age_min:.0f}min")

    WD_STATE.write_text(json.dumps(st))


if __name__ == "__main__":
    main()
