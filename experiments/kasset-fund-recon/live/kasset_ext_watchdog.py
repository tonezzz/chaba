#!/usr/bin/env python3
"""External dead-man switch for the KAsset/My-* page pipeline on tony-dell.

Runs on idc03 (always-on). Every 30min, SSHes to tony-dell and checks
the freshness signals behind Education:My-Funds-Portfolio and
Education:My-Portfolio (plus the gold-eval inputs My-Portfolio
reads). If tony-dell dies or any producer timer stalls, the wiki pages
silently serve stale recon data — this is the external check that can
still report it (the jobs live on the host they monitor).

Sibling of experiments/gold-thb-usd-causality/live/gold_ext_watchdog.py
— same SSH+state-file pattern, same ada-tg-relay :8911 alert door.

Checked signals (single ssh round-trip):

  FAST (~100min, jobs run every 30m via OnUnitActiveSec):
    bank-harvest/kasset_summary.json     mtime — kasset-recon.py
      rewrites it every kasset-my-page run (and weekly harvest)
    bank-harvest/my_funds.log            mtime — appended every
      kasset-my-page run
    bank-harvest/my_portfolio.log        mtime — appended every
      portfolio-my-page run
    gold-eval/ylg_email_sync.log         mtime — appended every
      ylg-email-sync run (30m, no market window)

  DAILY (~26h, on_calendar 06:45):
    bank-harvest/cash_summary.json       mtime — cash_positions.py
    bank-harvest/cash_positions.log      mtime

  WEEKLY (~8d, Sun 05:30 kasset-trade-harvest --search):
    bank-harvest/kasset-search/kasset_*.json newest mtime — the search
      caches refresh every weekly run even when no new mail arrives
      (kasset_trades.jsonl itself is merge-gated and can legitimately
      stay untouched for weeks, so it is NOT a cadence signal)

  STATE backstop (~120h):
    bank-harvest/my_funds_state.json     .at — sha1-gated: only written
      after a successful board-api /lesson post on content change.
      Freshness here proves the page actually updated, not just that
      the timer fired. Generous threshold because content only changes
      when NAV/statements move (business days; long holidays can
      legitimately approach it).
    bank-harvest/my_portfolio_state.json .at — same contract.

  GOLD window only (YLG Mon 06:00 - Sat 05:00 ICT, Mon <09:00 open
  grace — identical gating to gold_ext_watchdog; outside the window
  these self-SKIP legitimately):
    gold-eval/gold_tg_report_state.json  .last_ok
    gold-eval/watch_state.json           .ts
    gold-eval/my_gold_state.json         .ts
    (Redundant with gold-ext-watchdog by design — mutual dead-man:
    either watchdog alone still alerts if the other is dead.)

Alerts Tony's Ada DM via ada-tg-relay :8911 (localhost on idc03) when
tony-dell is unreachable or any signal exceeds its cadence. Alerts once
per incident-set; re-arms on recovery.

State: ~/.local/state/kasset-ext-watchdog.json
Systemd: kasset-ext-watchdog.timer every 30min (ssot.jobs.yml, host idc03).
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
STATE = STATE_DIR / "kasset-ext-watchdog.json"

FAST_MIN = 100          # ~3 missed 30-min periods + margin
DAILY_MIN = 26 * 60     # daily 06:45 job + margin
WEEKLY_MIN = 8 * 24 * 60
STATE_MIN = 120 * 60    # change-gated post state — see docstring
GOLD_STALE_MIN = 75     # parity with gold_ext_watchdog

# name -> (remote path under ~, max_age_min) — freshness = file mtime
MTIME_FILES = [
    ("kasset-summary", "bank-harvest/kasset_summary.json", FAST_MIN),
    ("kasset-my-page", "bank-harvest/my_funds.log", FAST_MIN),
    ("portfolio-my-page", "bank-harvest/my_portfolio.log", FAST_MIN),
    ("ylg-email-sync", "gold-eval/ylg_email_sync.log", FAST_MIN),
    ("cash-harvest", "bank-harvest/cash_summary.json", DAILY_MIN),
    ("cash-harvest-log", "bank-harvest/cash_positions.log", DAILY_MIN),
    ("kasset-trade-harvest", "bank-harvest/kasset-search", WEEKLY_MIN),
]
# name -> (remote path, json key, max_age_min) — freshness = parsed ts
JSON_FILES = [
    ("my-funds-state", "bank-harvest/my_funds_state.json", "at",
     STATE_MIN),
    ("my-portfolio-state", "bank-harvest/my_portfolio_state.json", "at",
     STATE_MIN),
]
# gold-eval window-gated set — name -> (path, key)
GOLD_FILES = [
    ("gold-report", "gold-eval/gold_tg_report_state.json", "last_ok"),
    ("gold-watch", "gold-eval/watch_state.json", "ts"),
    ("gold-my-page", "gold-eval/my_gold_state.json", "ts"),
]


def in_window(now):
    """YLG gold window: Mon 06:00 -> Sat 05:00 ICT (same as gold-ext)."""
    wd, t = now.weekday(), now.time()
    if wd == 5:                      # Sat: open until 05:00
        return t < time(5, 0)
    if wd == 6:                      # Sun: closed
        return False
    if wd == 0 and t < time(6, 0):   # Mon before open
        return False
    return True                      # Mon 06:00+ .. Fri all day


def gold_checks_active(now):
    if not in_window(now):
        return False
    # open grace: feeds need ~2-3h after GC=F reopen (parity w/ gold-ext)
    return not (now.weekday() == 0 and now.time() < time(9, 0))


def fetch_remote():
    """One ssh call: stat every watched path + cat the state JSONs.
    Returns {"mtime": {name: epoch|None}, "json": {name: doc|None}}
    or None when the host is unreachable."""
    parts = []
    for name, path, _ in MTIME_FILES:
        if path.endswith("kasset-search"):
            # newest weekly search-cache file is the harvest heartbeat
            parts.append(
                f'echo; echo "===M {name}"; '
                'f=$(ls -t ~/bank-harvest/kasset-search/kasset_*.json '
                '2>/dev/null | head -1); [ -n "$f" ] && stat -c %Y "$f" '
                '|| echo MISSING')
        else:
            parts.append(
                f'echo; echo "===M {name}"; '
                f'stat -c %Y ~/{path} 2>/dev/null || echo MISSING')
    for name, path, _key, _max in JSON_FILES:
        parts.append(
            f'echo; echo "===J {name}"; cat ~/{path} 2>/dev/null || true')
    for name, path, _key in GOLD_FILES:
        parts.append(
            f'echo; echo "===J {name}"; cat ~/{path} 2>/dev/null || true')
    try:
        out = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
             REMOTE, "; ".join(parts)],
            capture_output=True, text=True, timeout=40)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    res = {"mtime": {}, "json": {}}
    cur = None
    buf = []
    kind = None

    def flush():
        if cur is None:
            return
        text = "\n".join(buf).strip()
        if kind == "M":
            try:
                res["mtime"][cur] = int(text.splitlines()[-1])
            except Exception:
                res["mtime"][cur] = None
        else:
            res["json"][cur] = _try_json(text)

    for line in out.stdout.splitlines():
        if line.startswith("===M ") or line.startswith("===J "):
            flush()
            kind = line[3]
            cur, buf = line[5:].strip(), []
        else:
            buf.append(line)
    flush()
    return res


def _try_json(s):
    s = s.strip()
    if not s:
        return None
    try:
        return json.loads(s)
    except Exception:
        return None


def _age_min_from_epoch(epoch, now):
    if epoch is None:
        return float("inf")
    return (now.timestamp() - epoch) / 60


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


def _fmt_age(age_min):
    if age_min == float("inf"):
        return "missing"
    if age_min >= 60:
        return f"{age_min / 60:.1f}h"
    return f"{age_min:.0f}m"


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

    remote = fetch_remote()
    if remote is None:
        sig = "tony-dell-unreachable"
        if st.get("alerted") != sig:
            send_dm(
                "KASSET OPS DEAD-MAN: cannot reach tony-dell via ssh — "
                "kasset-trade-harvest, kasset-my-page, portfolio-my-page "
                "and the My-Funds/My-Portfolio wiki pages are down or the "
                "host is off. External check from idc03.")
            st["alerted"] = sig
            st["last_alert"] = now.isoformat()
            print(f"{now:%Y-%m-%d %H:%M} ICT ALERT {sig}")
        else:
            print(f"{now:%Y-%m-%d %H:%M} ICT still down "
                  f"({st.get('last_alert', '?')[:16]})")
        STATE.write_text(json.dumps(st))
        return

    silent = []
    for name, _path, max_age in MTIME_FILES:
        age = _age_min_from_epoch(remote["mtime"].get(name), now)
        if age > max_age:
            silent.append(f"{name}({_fmt_age(age)})")
    for name, _path, key, max_age in JSON_FILES:
        doc = remote["json"].get(name)
        age = _age_min(doc.get(key) if doc else None, now)
        if age > max_age:
            silent.append(f"{name}({_fmt_age(age)})")

    gold_active = gold_checks_active(now)
    if gold_active:
        for name, _path, key in GOLD_FILES:
            doc = remote["json"].get(name)
            age = _age_min(doc.get(key) if doc else None, now)
            if age > GOLD_STALE_MIN:
                silent.append(f"{name}({_fmt_age(age)})")

    if silent:
        sig = ",".join(s.split("(")[0] for s in silent)
        if st.get("alerted") != sig:
            gold_note = ("" if gold_active else
                         " (gold-eval checks parked — outside YLG "
                         "window)")
            send_dm(
                f"KASSET OPS DEAD-MAN: {', '.join(silent)} stale on "
                f"tony-dell (ssh reachable — host is up, jobs are not "
                f"producing). My-Funds-Portfolio / My-Portfolio may be "
                f"serving old recon data. Check bank-harvest/*.log + "
                f"kasset/portfolio timers (ssot.jobs.yml).{gold_note}")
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
        print(f"{now:%Y-%m-%d %H:%M} ICT ok"
              f"{' gold=active' if gold_active else ''}")

    STATE.write_text(json.dumps(st))


if __name__ == "__main__":
    main()
