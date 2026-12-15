#!/usr/bin/env python3
"""Dead-man switch for gold_tg_report.py — alerts when the 30-min gold
report stops during the trading window.

The reporter writes ~/gold-eval/gold_tg_report_state.json {last_ok} only
after a successful /send. This watchdog runs every 30min and, inside the
YLG window (Mon 06:00 - Sat 05:00 ICT), alerts via @ChabaGoldBot group
when ~/.config/secrets/gold-tg-bot.env exists (OPS-2107), else Tony's
Ada DM via ada-tg-relay :8911 — the DM is also the fallback if the gold
bot send fails. Aux state files (watch_state.json, my_gold_state.json)
are watched too — those scripts self-SKIP on stale feeds, so a dead
watcher looks like a clean run without this check. Since OPS-2421 it
also asserts mtime freshness (<26h) of the daily lab-chain artifacts —
benchmark.json + the six jump_hazard_{,thb_}{up,dn,abs2}.csv — because
the chain masks every back-half step with `|| true` and a dead hazard
step otherwise holes the evidence clock silently.
Alerts once per incident-set; re-arms when all sources recover or the
window closes.

Systemd: gold-report-watchdog.timer every 30min (was cron 7,37 * * * *).
State: ~/gold-eval/gold_watchdog_state.json
"""
import json
import subprocess
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tg_send

ICT = timezone(timedelta(hours=7))
HOME = Path.home() / "gold-eval"
REPORT_STATE = HOME / "gold_tg_report_state.json"
WD_STATE = HOME / "gold_watchdog_state.json"
AUX_STATES = [                      # name -> state file written every run
    ("gold-watch", HOME / "watch_state.json"),
    ("gold-my-page", HOME / "my_gold_state.json"),
]
STALE_MIN = 75          # ~2 missed 30-min runs + margin
# Daily-chain output freshness (OPS-2421): the lab ExecStart masks
# every back-half step with `|| true`, so a dead jump_hazard/benchmark
# step leaves the unit green while the evidence clock silently holes.
# The chain runs daily 06:30 (OnCalendar=*-*-*, incl. weekends) so a
# flat 26h mtime threshold has no weekend false-positive. Checked only
# inside the market window — worst-case detection ~48h (Sat fail ->
# Mon 06:00 first in-window tick), still far better than silence.
LAB_DATA = (Path(__file__).resolve().parent.parent / "data")
LAB_ARTIFACTS = (
    [("lab-benchmark", LAB_DATA / "benchmark.json")]
    + [(f"hazard-{leg}{lbl}",
        LAB_DATA / f"jump_hazard_{leg}{lbl}.csv")
       for leg in ("", "thb_") for lbl in ("up", "dn", "abs2")]
)
LAB_STALE_H = 26.0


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
    """Alert -> @ChabaGoldBot group when creds exist (OPS-2107), else
    Tony's Ada DM via ada-tg-relay :8911. The DM stays as fallback: if the
    gold bot itself is the broken thing, the dead-man alert must still
    reach Tony."""
    resp = tg_send.send_gold_bot(text)
    if resp is not None and resp.get("ok"):
        return True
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

    # open grace: GC=F reopens Sun 18:00 ET (~Mon 06:00 ICT) but watch/
    # report self-SKIP until a <3h-fresh bar prints and then need one
    # successful send — weekend-stale state files false-alerted at 07:00.
    if now.weekday() == 0 and now.time() < time(9, 0):
        WD_STATE.write_text(json.dumps(st))
        print(f"{now:%Y-%m-%d %H:%M} ICT open-grace (Mon <09:00)")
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

    silent = []
    if age_min > STALE_MIN:
        silent.append("gold-report")
    for name, path in AUX_STATES:
        ts = None
        if path.exists():
            try:
                ts = datetime.fromisoformat(
                    json.loads(path.read_text()).get("ts", ""))
            except Exception:
                ts = None
        age = ((now - ts).total_seconds() / 60 if ts else float("inf"))
        if age > STALE_MIN:
            silent.append(name)

    # daily lab-chain artifacts: mtime freshness (OPS-2421)
    now_ts = now.timestamp()
    for name, path in LAB_ARTIFACTS:
        try:
            age_h = (now_ts - path.stat().st_mtime) / 3600.0
        except OSError:
            age_h = float("inf")
        if age_h > LAB_STALE_H:
            silent.append(name)

    if silent:
        sig = ",".join(silent)
        if st.get("alerted") != sig:
            detail = (f"last ok {last_ok:%Y-%m-%d %H:%M} ICT"
                      if last_ok else "no successful report on record")
            send_dm(
                f"GOLD OPS silent — {sig}. Report: {detail}. "
                f"Aux states: ~/gold-eval/*.json on tony-dell; jobs are "
                f"systemd timers gold-* (ssot.jobs.yml).")
            st["alerted"] = sig
            st["last_alert"] = now.isoformat()
            print(f"{now:%Y-%m-%d %H:%M} ICT ALERT silent={sig}")
        else:
            print(f"{now:%Y-%m-%d %H:%M} ICT still silent "
                  f"({st.get('last_alert','?')[:16]})")
    else:
        if st.get("alerted"):
            st["alerted"] = False    # recovered
            print(f"{now:%Y-%m-%d %H:%M} ICT recovered")
        print(f"{now:%Y-%m-%d %H:%M} ICT ok report_age={age_min:.0f}min")

    WD_STATE.write_text(json.dumps(st))


if __name__ == "__main__":
    main()
