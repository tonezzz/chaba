#!/usr/bin/env python3
"""job-health-sweep — declared-job failure sweep -> board-api card.

card job-health-sweep-consecutive-failure-alerts (OPS-1015, 2026-11-26):
three con01 jobs sat dead for up to a month — missing node_modules, a
disabled timer, a spend-capped API key — and no dashboard watched any of
them. The alerting gap is systemic: any declared job on any host can die
silently. This is the job-level complement to runner-fleet-health (which
covers host-level silence — a dead sweep can't report itself).

Runs per-host from the rendered systemd user timer job-health-sweep.timer
(declared in ssot.jobs.yml for the jobs hosts). Each tick:

  1. enumerates this host's jobs — ssot.jobs.yml host: match,
     dispatch: systemd, enabled != false — plus a drift pass over
     ~/.config/systemd/user/*.service for rendered 'job:<id>'
     Description tags whose id is NOT declared here (stale units
     surviving a host move — the duplicate-unit pitfall);
  2. per declared job checks the installed <id>.service/.timer pair:
     missing unit files, timer disabled/masked, timer inactive (the
     never-fires case), then counts consecutive failed activations in
     the user journal since the last Finished/Deactivated-success;
  3. alerts through board-api: one auto card job-auto-health-<host>
     (review/triage), comments on state change only — new failure,
     still-failing daily summary, recovered — auto-close when green.

Thresholds (card spec): >=3 consecutive failed activations, or >=1
attempt with zero successes inside the journal window. Journal
retention can be <30d on small hosts — counting simply covers whatever
the journal retains (degrades to failed-since-boot; the report notes
coverage). OPS-0581 exit contract: findings ride the board, so exit 0
when the sweep completes; exit 1 only when the sweep itself cannot run
(manifest unreadable, user systemd unreachable) — that failure is the
unit's own journal signal for the next tick.

Env: BOARD_API / RUNNER_API override the board-api base URL,
     JOB_SWEEP_STATE, JOB_SWEEP_WINDOW (default '7 days ago'),
     JOB_SWEEP_NO_ALERT=1 (evaluate + print, no board writes).
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - all jobs hosts ship PyYAML
    sys.stderr.write("job-health-sweep: PyYAML required (ssot.jobs.yml)\n")
    sys.exit(2)

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "lib"))
# expected_alert_exit contract lives in scripts/lib/alert_exit.py —
# shared with the timer-timeline collector + timer-sentinel so all
# watchdogs read the same markers (card timer-sentinel-expected-alert-
# exit-gap). Re-exported names keep this module's surface unchanged.
from alert_exit import (  # noqa: E402
    ALERT_EXIT_MARKERS, alert_exit_grep, alert_exit_ok)
MANIFEST = REPO / "docs" / "ssot" / "infrastructure" / "ssot.jobs.yml"
UNIT_DIR = Path.home() / ".config" / "systemd" / "user"
STATE = Path(os.environ.get(
    "JOB_SWEEP_STATE",
    str(Path.home() / ".local/state/job-health-sweep.json"))).expanduser()
BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
# OPS-1529: a 30d JSON journal for one busy unit (yomi-update-all, 496k
# lines) blew the old 60s probe timeout and left the sweep blind. Narrow
# the default scan so journalctl emits far fewer lines; the failure
# thresholds are unchanged and still catch streaks/zero-success windows.
# Follow-up: 14d still scanned too much on large/busy journals; 7d keeps
# consecutive-fail/zero-success detection intact while cutting scan volume.
WINDOW = os.environ.get("JOB_SWEEP_WINDOW", "7 days ago")

CONSEC_MIN = 3
# Some watch jobs (retry-storm-watch, aihub-credit-usage-sweep) deliberately
# exit nonzero when they file an alert — that nonzero exit IS their alerting
# contract, not a broken activation. The newest activation ending in one
# of the shared ALERT_EXIT_MARKERS (scripts/lib/alert_exit.py) counts as a
# successful completion for health purposes; a failure without a marker
# still flags normally.
SUMMARY_EVERY_S = 20 * 3600      # still-failing digest cadence (~daily)
# Chronic escalation (card fleet-jobs-chronic-failure-triage,
# 2026-12-18): a job failing >7d or >=CHRONIC_CONSEC consecutive
# activations gets a dedicated job-chronic-<job>-<host> pin card —
# the per-host job-auto-health triage blob drowns offenders that
# persist for weeks (doc-mirror@con01 consec=32 et al). Thresholds
# mirror scripts/chaba/fleet-status.py's chronic age-class.
CHRONIC_CONSEC = 20
CHRONIC_AGE_S = 7 * 86400
# OPS-1529: 60s was too tight for large per-unit JSON journals; a timeout
# here is sweep-level blindness, not a job failure. Bounded headroom only.
# Narrow window (above) is the primary guard; timeout stays generous.
JOURNAL_TIMEOUT = 240
CTL_TIMEOUT = 15
MAX_ERROR_LEN = 160
MAX_COMMENT_JOBS = 6             # beyond this, batch new-failures into one

JOB_TAG_RE = re.compile(r"job:([A-Za-z0-9_-]+)")
DESC_TAG_RE = re.compile(r"^Description=[^\n]*?job:([^\s,\)]+)", re.M)
FWR_RE = re.compile(r"Failed with result '([^']+)'")
BOILER_RE = re.compile(
    r"^(Starting |Started |Finished |Failed to start |Deactivated|"
    r"Consumed |Scheduled |Stopped |Stopping |start operation|"
    r"Condition check|Job for|Listening on|"
    r"[A-Za-z0-9_.@-]+\.service:)")


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def detect_host() -> str:
    return socket.gethostname().split(".")[0].replace("-", "_")


def load_jobs(manifest: Path, host: str) -> list[dict]:
    """Declared dispatch:systemd jobs for this host (renderer parity)."""
    man = yaml.safe_load(Path(manifest).read_text())
    jobs = []
    for j in (man or {}).get("jobs", []):
        if j.get("host") != host or j.get("dispatch") != "systemd":
            continue
        if not j.get("enabled", True):
            continue
        jobs.append({"id": str(j["id"]),
                     "name": str(j.get("name") or j["id"]),
                     "expected_alert_exit":
                         bool(j.get("expected_alert_exit", False))})
    return jobs


def sh(args: list[str], timeout: int = CTL_TIMEOUT) -> tuple[int, str]:
    try:
        r = subprocess.run(args, capture_output=True, text=True,
                           timeout=timeout)
        return r.returncode, (r.stdout or "").strip()
    except Exception as e:
        return 127, f"{type(e).__name__}: {e}"


def systemctl_user(*args: str) -> tuple[int, str]:
    return sh(["systemctl", "--user", *args])


def user_manager_ok() -> tuple[bool, str]:
    # is-system-running exits nonzero on 'degraded' too — judge by the
    # state word, not the rc (degraded is normal: some unit is failed).
    _rc, out = systemctl_user("is-system-running")
    state = out.splitlines()[-1].strip() if out else ""
    return state in ("running", "degraded", "starting",
                     "initializing"), state or "no output"


def _parse_json_events(out: str) -> list:
    events = []
    for line in out.splitlines():
        try:
            e = json.loads(line)
        except Exception:
            continue
        ts = e.get("__REALTIME_TIMESTAMP")
        msg = e.get("MESSAGE") or ""
        if ts and msg.strip():
            events.append((int(ts), msg.rstrip("\n")))
    return events


def _journal_json(args: list[str]) -> tuple[list, str]:
    """(events, err) — events are (ts_us, message) oldest->newest."""
    rc, out = sh(args, timeout=JOURNAL_TIMEOUT)
    if rc != 0:
        return [], out[:200] or f"rc={rc}"
    return _parse_json_events(out), ""


def journal_marker_events(unit: str, since: str) -> tuple[list, str]:
    """Lifecycle/alert markers only.

    MEM-1646: buffering each unit's full 14d JSON journal (x8 workers)
    peaked at ~8.7GB RSS on idc03 and got the sweep OOM-killed. Every
    MESSAGE analyze_unit / alert_exit_ok consumes is a lifecycle marker
    or an alert-contract line, so --grep emits ~1000x fewer lines; job
    stdout is refetched per-unit only for failing activations
    (enrich_last_error)."""
    grep = alert_exit_grep(unit)
    base = ["journalctl", "--user", "-u", unit, "--since", since,
            "-o", "json", "--no-pager", "-q"]
    rc, out = sh(base[:4] + ["--grep", grep] + base[4:],
                 timeout=JOURNAL_TIMEOUT)
    if rc == 1:
        # --grep exits 1 on an empty result set — units with no journal
        # entries in the window (or, rarely, entries but no markers).
        # Re-read unfettered so empty units stay green and the rare
        # marker-less unit keeps full fidelity (its volume is bounded
        # by having no lifecycle lines at all).
        return _journal_json(base)
    if rc != 0:
        return [], out[:200] or f"rc={rc}"
    return _parse_json_events(out), ""


def _ts_arg(ts_us: int) -> str:
    return datetime.fromtimestamp(ts_us / 1e6).astimezone().strftime(
        "%Y-%m-%d %H:%M:%S.%f")


def journal_window_events(unit: str, start_us: int,
                          end_us: int) -> tuple[list, str]:
    """Full-fidelity events for one activation window — last_error
    recovery only, never the whole sweep window."""
    return _journal_json(
        ["journalctl", "--user", "-u", unit,
         "--since", _ts_arg(start_us),
         "--until", _ts_arg(end_us + 5_000_000),
         "-o", "json", "--no-pager", "-q"])


def _newest_failed_bounds(unit: str,
                          events: list) -> tuple[int, int] | None:
    """(start_us, fail_us) bounding the newest failed activation —
    its Started/Starting marker through its 'Failed to start' marker."""
    fidx = -1
    for i in range(len(events) - 1, -1, -1):
        if events[i][1].startswith(f"Failed to start {unit}"):
            fidx = i
            break
    if fidx < 0:
        return None
    start_us = events[0][0]
    for j in range(fidx - 1, -1, -1):
        m = events[j][1]
        if m.startswith(f"Starting {unit}") or \
                m.startswith(f"Started {unit}"):
            start_us = events[j][0]
            break
    return start_us, events[fidx][0]


_ERR_LINE_RE = re.compile(
    r"error|fail|exception|traceback|denied|timeout|refused|"
    r"unreachable|missing|no such", re.I)


def enrich_last_error(unit: str, marker_events: list) -> str:
    """Best error line from the newest failed activation's full journal
    window. Returns "" when there is nothing better than the marker
    pass's 'Failed with result' fallback."""
    bounds = _newest_failed_bounds(unit, marker_events)
    if not bounds:
        return ""
    win, werr = journal_window_events(unit, *bounds)
    if werr:
        return ""
    cands = [m for _ts, m in reversed(win) if _is_informative(m)]
    for c in cands:
        if _ERR_LINE_RE.search(c):
            return c[:MAX_ERROR_LEN]
    return cands[0][:MAX_ERROR_LEN] if cands else ""


def _is_ok(msg: str, unit: str) -> bool:
    return (msg.startswith(f"Finished {unit}")
            or f"{unit}: Deactivated successfully" in msg
            or f"{unit}: Succeeded" in msg)


def _is_informative(msg: str) -> bool:
    s = msg.strip()
    return len(s) >= 4 and not BOILER_RE.match(s)


def analyze_unit(unit: str, events: list) -> dict:
    """Consecutive-failure streak + window totals from journal events.

    Streak walk is newest->oldest. Per-activation markers are single:
    'Failed to start <unit>' ends a failed activation, 'Finished <unit>'
    (or Deactivated-successfully/Succeeded) ends a good one — the pair
    '<unit>: Failed with result' always sits just OLDER than its
    'Failed to start', so a skip flag dedupes it. Job stdout lines are
    collected only inside the NEWEST failed activation for last_error.
    """
    consec = 0
    skip_fwr = False
    collecting = False
    error_done = False
    cands: list[str] = []
    reason = ""
    last_fail_ts = 0

    for ts, msg in reversed(events):
        if msg.startswith(f"Starting {unit}") or \
                msg.startswith(f"Started {unit}"):
            if consec:
                error_done = True      # left the newest failed activation
            continue
        if _is_ok(msg, unit):
            break
        if msg.startswith(f"Failed to start {unit}"):
            consec += 1
            collecting = True
            skip_fwr = True
            if not last_fail_ts:
                last_fail_ts = ts
            continue
        if f"{unit}: Failed with result" in msg:
            if skip_fwr:
                skip_fwr = False       # pairs with the Failed to start
            else:
                consec += 1            # orphan failure marker
                if not last_fail_ts:
                    last_fail_ts = ts
            m = FWR_RE.search(msg)
            if m and not reason:
                reason = m.group(1)
            continue
        if collecting and not error_done and _is_informative(msg):
            cands.append(msg)          # newest-first: first hit = latest

    fails = sum(1 for _, m in events
                if m.startswith(f"Failed to start {unit}"))
    finished = sum(1 for _, m in events
                   if m.startswith(f"Finished {unit}"))
    deact = sum(1 for _, m in events
                if f"{unit}: Deactivated successfully" in m
                or f"{unit}: Succeeded" in m)
    successes = finished or deact
    attempts = fails + successes

    last_error = ""
    for c in cands:                   # cands are newest-first
        if re.search(r"error|fail|exception|traceback|denied|timeout|"
                     r"refused|unreachable|missing|no such", c, re.I):
            last_error = c
            break
    if not last_error and cands:
        last_error = cands[0]
    if not last_error and reason:
        last_error = f"Failed with result '{reason}'"

    oldest = events[0][0] if events else 0
    return {
        "consec": consec,
        "fails": fails,
        "successes": successes,
        "attempts": attempts,
        "entries": len(events),
        "oldest_ts": oldest,
        "last_fail_ts": last_fail_ts,
        "last_error": last_error[:MAX_ERROR_LEN],
    }


_SELF_JID = ""


def self_service_jid() -> str:
    """Job id of the systemd unit this sweep is running inside, or ''
    when run outside a unit (manual/debug invocation)."""
    global _SELF_JID
    if _SELF_JID:
        return _SELF_JID
    try:
        cg = Path("/proc/self/cgroup").read_text()
    except Exception:
        return ""
    # cgroup path nests units (user@1000.service/.../job-x.service) —
    # the leaf unit is the last match.
    ms = re.findall(r"([A-Za-z0-9_.@:-]+)\.service", cg)
    _SELF_JID = ms[-1] if ms else ""
    return _SELF_JID


_SPAN_UNITS = {"us": 1e-6, "ms": 1e-3, "s": 1.0, "sec": 1.0,
               "second": 1.0, "seconds": 1.0, "m": 60.0, "min": 60.0,
               "mins": 60.0, "minute": 60.0, "minutes": 60.0,
               "h": 3600.0, "hr": 3600.0, "hour": 3600.0, "hours": 3600.0,
               "d": 86400.0, "day": 86400.0, "days": 86400.0,
               "w": 604800.0, "week": 604800.0, "weeks": 604800.0}


def _span_sec(s: str) -> float | None:
    """Parse a systemd time span ('1min', '1h 30min', '3600') -> seconds.
    Bare numbers are seconds (systemd.time convention for these fields)."""
    s = (s or "").strip()
    if not s:
        return None
    total, i, n = 0.0, 0, len(s)
    matched = False
    while i < n:
        while i < n and s[i].isspace():
            i += 1
        m = re.match(r"(\d+(?:\.\d+)?)\s*([A-Za-z]*)", s[i:])
        if not m:
            return None
        val, unit = float(m.group(1)), m.group(2).lower()
        if unit:
            if unit not in _SPAN_UNITS:
                return None
            total += val * _SPAN_UNITS[unit]
        else:
            total += val
        matched = True
        i += m.end()
    return total if matched else None


def _timer_recur_sec(tim: Path) -> tuple[bool, float | None]:
    """(has_oncalendar, shortest recurring relative interval seconds).

    Recurring relative directives are OnActiveSec/OnUnitActiveSec/
    OnUnitInactiveSec. OnBootSec/OnStartupSec fire once per boot/
    manager start and do not recur, so they don't bound staleness.
    Returns (False, None) for boot-only timers — their no-elapse state
    after first fire is normal."""
    try:
        text = tim.read_text(errors="replace")
    except Exception:
        return False, None
    has_cal = bool(re.search(r"(?m)^\s*OnCalendar\s*=", text))
    best = None
    for m in re.finditer(
            r"(?m)^\s*(OnActiveSec|OnUnitActiveSec|OnUnitInactiveSec)"
            r"\s*=\s*(\S+)", text):
        sec = _span_sec(m.group(2))
        if sec and sec > 0 and (best is None or sec < best):
            best = sec
    return has_cal, best


def _systemd_ts(s: str) -> float | None:
    """Parse `systemctl show` timestamps like
    'Sat 2026-12-19 17:09:44 +07' -> epoch, or None.
    systemd prints hour-only offsets ('+07') which %z rejects — pad
    to '+0700' first."""
    s = (s or "").strip()
    if not s:
        return None
    s = re.sub(r"([+-]\d{2})$", r"\g<1>00", s)
    for fmt in ("%a %Y-%m-%d %H:%M:%S %z", "%Y-%m-%d %H:%M:%S %z"):
        try:
            return datetime.strptime(s, fmt).timestamp()
        except Exception:
            continue
    return None


# A relative (non-OnCalendar) timer with no next elapse is only
# suspicious when its last trigger is older than ~3 cadences (10min
# floor — the sweep ticks hourly anyway). Transient unarmed windows are
# normal while the triggered oneshot cycles (2026-12-19 idc02 flap:
# takeout-nest-pack-worker / kk-mac-model-status flagged
# timer-no-next-elapse while firing every ~1min).
RECUR_STALE_FACTOR = 3.0
RECUR_STALE_FLOOR_S = 600.0


def timer_problems(jid: str) -> tuple[list[str], dict, str]:
    """Installed-pair + timer-state problems for one declared job.

    Returns (probs, info, probe_err). probe_err non-empty means a
    systemctl probe itself failed, so the timer verdict is
    inconclusive — the caller routes it to the sweep:probes
    pseudo-verdict instead of flagging the unit. 2026-12-18 tony_dell
    flap: `systemctl --user show` hit CTL_TIMEOUT under load, parsed
    to empty elapses, and flagged a rotating subset of healthy timers
    timer-no-next-elapse (all self-recovered next sweep)."""
    probs = []
    svc = UNIT_DIR / f"{jid}.service"
    tim = UNIT_DIR / f"{jid}.timer"
    missing = [p.name for p in (svc, tim) if not p.exists()]
    if missing:
        probs.append("units-missing:" + ",".join(missing))
        return probs, {}, ""
    info = {}
    rc, en = systemctl_user("is-enabled", f"{jid}.timer")
    info["timer_enabled"] = en or f"rc={rc}"
    if rc == 127 or (rc != 0 and not en):
        # no answer from the manager (timeout rc=127, or transport
        # failure with empty stdout) — inconclusive, not 'not-enabled'
        return probs, info, f"{jid}.timer is-enabled probe failed"
    if en != "enabled":
        probs.append(f"timer-not-enabled:{en or 'unknown'}")
    rc, ac = systemctl_user("is-active", f"{jid}.timer")
    info["timer_active"] = ac or f"rc={rc}"
    if rc == 127 or (rc != 0 and not ac):
        return probs, info, f"{jid}.timer is-active probe failed"
    if ac in ("inactive", "failed"):
        probs.append(f"timer-inactive:{ac}")
    elif ac == "active":
        # active-but-elapsed passes is-active yet never fires again —
        # the 2026-12-06 idc02 opencode-models-verify wedge sat
        # 'active (elapsed)' with Trigger: n/a for 30h while the unit
        # logged 'Cannot add dependency job, bad unit file setting'.
        # Unset elapses render as realtime='' + monotonic='infinity'
        # (same signature as a nonexistent unit) — a declared recurring
        # job must carry a next elapse on at least one clock.
        rc2, props = systemctl_user(
            "show", f"{jid}.timer",
            "-p", "NextElapseUSecRealtime", "-p", "NextElapseUSecMonotonic",
            "-p", "LastTriggerUSec")
        kv = dict(l.split("=", 1) for l in props.splitlines()
                  if "=" in l)
        if rc2 != 0 or not kv:
            # probe failed — empty elapses here are NOT evidence of a
            # wedged timer (the 2026-12-18 false-positive vector)
            info["timer_next_elapse"] = "probe-error"
            return probs, info, f"{jid}.timer show probe failed"
        rt = (kv.get("NextElapseUSecRealtime") or "").strip()
        mt = (kv.get("NextElapseUSecMonotonic") or "").strip()
        rt_ok = rt not in ("", "0")
        mt_ok = mt not in ("", "0", "infinity")
        info["timer_next_elapse"] = rt if rt_ok else (
            mt if mt_ok else "none")
        if not (rt_ok or mt_ok):
            # A sweep cannot reliably observe its own just-triggered
            # timer — the elapse is recomputed while we run, so the
            # self-probe raced every hourly tick (job-health-sweep
            # flagged itself 60+ consecutive sweeps, 2026-12-19).
            if jid == self_service_jid():
                info["timer_next_elapse"] += " (self-probe: skipped)"
                return probs, info, ""
            has_cal, recur = _timer_recur_sec(tim)
            if not has_cal:
                if recur is None:
                    # boot-only trigger — no elapse after first fire
                    # is the normal end state, not a wedge
                    info["timer_next_elapse"] += " (boot-only: skipped)"
                    return probs, info, ""
                last = _systemd_ts(kv.get("LastTriggerUSec") or "")
                stale_after = max(RECUR_STALE_FACTOR * recur,
                                  RECUR_STALE_FLOOR_S)
                if last and (time.time() - last) < stale_after:
                    # cycling normally — empty elapse is a transient
                    # re-arm window, not a wedge
                    info["timer_next_elapse"] += " (transient: skipped)"
                    return probs, info, ""
            probs.append("timer-no-next-elapse")
    return probs, info, ""


def undeclared_units(declared: set[str]) -> dict[str, list[str]]:
    """job:<id> tags in installed *.service files absent from `declared` —
    stale units surviving a host move / manifest removal."""
    found: dict[str, list[str]] = {}
    try:
        files = list(UNIT_DIR.glob("*.service"))
    except Exception:
        return found
    for p in files:
        try:
            head = p.read_text(errors="replace")[:4000]
        except Exception:
            continue
        m = DESC_TAG_RE.search(head)
        if m:
            jid = m.group(1)
            if jid not in declared:
                found.setdefault(jid, []).append(p.name)
    return found


def evaluate(jobs: list[dict], since: str,
             workers: int = 8) -> tuple[dict[str, dict], list[str]]:
    """Per-job verdicts. Returns ({key: verdict}, probe_errors)."""
    verdicts: dict[str, dict] = {}
    errors: list[str] = []

    def probe(job: dict) -> tuple[str, dict, str]:
        jid = job["id"]
        v = {"id": jid, "name": job["name"], "reasons": [],
             "unit": f"{jid}.service"}
        probs, _info, perr = timer_problems(jid)
        v["reasons"].extend(probs)
        errs = [perr] if perr else []
        events, jerr = journal_marker_events(v["unit"], since)
        if jerr:
            errs.append(f"{jid}: journalctl failed: {jerr}")
            return jid, v, "; ".join(errs)
        a = analyze_unit(v["unit"], events)
        if a["consec"] >= 1:
            # Marker pass drops job stdout — refetch just the newest
            # failed activation for a real last_error line (MEM-1646).
            a["last_error"] = (enrich_last_error(v["unit"], events)
                               or a["last_error"])
        if job.get("expected_alert_exit") and \
                alert_exit_ok(v["unit"], events):
            # Nonzero exit with the declared alert marker is a completed
            # activation (the job's alert contract), not a failed one.
            # Keep fails/attempts intact for the audit trail, but clear
            # the streak and credit one success so the verdict stays green.
            a["consec"] = 0
            a["successes"] = max(a["successes"], 1)
        v.update(a)
        if a["consec"] >= CONSEC_MIN:
            v["reasons"].append(f"consecutive-failures:{a['consec']}")
        elif a["attempts"] >= 1 and a["successes"] == 0:
            v["reasons"].append(
                f"zero-successes:{a['attempts']} attempt(s), "
                "0 success(es) in journal window")
        return jid, v, "; ".join(errs)

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for jid, v, err in ex.map(probe, jobs):
            verdicts[jid] = v
            if err:
                errors.append(err)
    return verdicts, errors


# ------------------------------------------------------------ board-api
def api(path: str, body: dict | None = None, timeout: int = 30):
    """POST/GET board-api. Returns (status, json|None, err)."""
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url, headers={
                "User-Agent": "job-health-sweep/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "job-health-sweep/1.0"})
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


def card_exists(card_id: str) -> tuple[str, str]:
    """('missing'|'open'|'done'|'error', detail)."""
    st, payload, err = api(f"/card/{card_id}")
    if st == 404:
        return "missing", ""
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error", err or f"http {st}"
    col = (payload.get("card") or {}).get("column") or "backlog"
    return ("done" if col == "done" else "open"), col


def post(path: str, body: dict) -> tuple[bool, str]:
    st, payload, err = api(path, body)
    if st == 200 and isinstance(payload, dict) and payload.get("ok"):
        return True, str(payload.get("message") or "")
    # /card create returns {ok:True,...}; a duplicate-id 400 is loud too
    return False, f"http {st}: {err or payload}"


def comment(card_id: str, text: str, req: str = "") -> bool:
    body = {"id": card_id, "from": "chaba", "text": text[:500]}
    if req:
        body["request_id"] = req
    ok, msg = post("/comment", body)
    if not ok:
        sys.stderr.write(f"job-health-sweep: comment failed: {msg}\n")
    return ok


def fmt_verdict(v: dict, host: str) -> str:
    bits = [f"{v['id']} ({v['name']})"]
    bits.append("; ".join(v["reasons"]))
    if v.get("attempts"):
        bits.append(
            f"journal: {v['attempts']} attempt(s), "
            f"{v['successes']} success(es), consec-fail={v['consec']}")
    if v.get("last_error"):
        bits.append(f"last error: '{v['last_error']}'")
    return " — ".join(bits)


def fmt_verdict_short(v: dict) -> str:
    """~60-char one-liner for flood-batch comments (500-char cap)."""
    kinds = ",".join(r.split(":", 1)[0] for r in v["reasons"])
    extra = f" consec={v['consec']}" if v.get("consec") else ""
    return f"{v['id']}[{kinds}{extra}]"


def ensure_card(card_id: str, host: str, failing: dict[str, dict],
                exists: str) -> bool:
    """Create (or reopen) the per-host auto card. Returns True when the
    card is known-open afterwards."""
    n = len(failing)
    if exists == "missing":
        names = ", ".join(sorted(failing))[:300]
        body = {
            "id": card_id,
            "title": f"Job health sweep — declared-job failures on {host}",
            "column": "review",
            "review_kind": "triage",
            "program": "chaba-ci",
            "priority": "high" if n >= 3 else "medium",
            "tags": ["ops", "jobs", "job-health-sweep", host],
            "brief": ("Automated per-host sweep (scripts/ops/"
                      "job-health-sweep.py, ssot.jobs.yml "
                      "job-health-sweep) found declared jobs that are "
                      "failing, never firing, or running stale units. "
                      "Each comment names the job, the journal/systemd "
                      "evidence, and the consecutive-fail count. Fix on "
                      "the host; the card auto-closes when green."),
            "note": (f"{n} failing job(s) on {host}: {names}. "
                     "Generated by job-health-sweep — do not dispatch."),
            "help": ("Investigate on the host: `journalctl --user -u "
                     "<job>.service -n 100` for the failure tail, "
                     "`systemctl --user list-timers` / `is-enabled "
                     "<job>.timer` for never-fires cases, and "
                     "`systemctl --user cat <job>.service` for unit "
                     "drift. Declared set: docs/ssot/infrastructure/"
                     "ssot.jobs.yml host: " + host + "."),
            "text": "auto-card from job-health-sweep",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok:
            return True
        # duplicate-id race -> treat as existing and let comments land
        if "already exists" in msg:
            return True
        sys.stderr.write(f"job-health-sweep: card create failed: {msg}\n")
        return False
    if exists == "done":
        ok, msg = post("/action", {"id": card_id, "do": "move",
                                   "column": "review", "from": "chaba"})
        if ok:
            comment(card_id,
                    f"[job-health-sweep] {n} job(s) failing again on "
                    f"{host} — card reopened.")
            return True
        sys.stderr.write(f"job-health-sweep: reopen failed: {msg}\n")
        return False
    return exists == "open"


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"jobs": {}}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
    tmp.replace(STATE)


def _parse_ts(s: str) -> float:
    try:
        return datetime.fromisoformat(s).timestamp()
    except Exception:
        return 0.0


# ------------------------------------------------------- chronic pins
def chronic_card_id(host: str, key: str) -> str:
    """Deterministic pin-card id for a failing job key ('demo',
    'unit:foo', 'sweep:probes') on this host — board-api ids allow
    [a-z0-9-] only, max 61 chars."""
    slug = re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-") or "job"
    hd = host.replace("_", "-")
    room = 61 - len("job-chronic-") - len(hd) - 1
    slug = slug[:max(8, room)].strip("-")
    return f"job-chronic-{slug}-{hd}"


def is_chronic(v: dict, ent: dict, now_ts: float) -> bool:
    """Chronic = >=CHRONIC_CONSEC consecutive failures OR first_seen
    older than CHRONIC_AGE_S. consec comes from the LIVE verdict (the
    state copy only feeds first_seen)."""
    if int(v.get("consec") or 0) >= CHRONIC_CONSEC:
        return True
    fs = _parse_ts(str(ent.get("first_seen") or ""))
    return bool(fs) and (now_ts - fs) > CHRONIC_AGE_S


def chronic_pin_card(host: str, key: str, v: dict, ent: dict,
                     today: str) -> None:
    """Ensure/refresh the job-chronic-* pin card for one failing job.
    Idempotent across hourly ticks: the chronic_card state flag +
    once-daily chronic_ping stamp keep it to ~1 board touch/day/pin.
    Board errors leave the flags set so the next tick retries."""
    cid = chronic_card_id(host, key)
    ent["chronic_card"] = cid
    if ent.get("chronic_ping") == today[:10]:
        return
    exists, _det = card_exists(cid)
    if exists == "error":
        return                     # board unreachable — retry next tick
    since_s = str(ent.get("first_seen") or today)[:10]
    streak = (f"consec={v.get('consec', 0)}, failing since {since_s}, "
              f"reasons: {'; '.join(v.get('reasons') or [])[:200]}")
    if exists == "missing":
        # job_green backstop (kanban-review-heap-auto-triage): real job
        # ids get an auto_done_when kanban-act can evaluate on the
        # job-runs plane; 'unit:'/'sweep:' pseudo-keys have no run
        # envelopes — the producer unpin below stays their close path.
        adw = [] if key.startswith(("unit:", "sweep:")) else [
            f"job_green:{key}@{host}"]
        body = {
            "id": cid,
            "title": f"Chronic job failure — {key} on {host}",
            "column": "review",
            "review_kind": "triage",
            "autonomy": "t2",
            "auto_done_when": adw,
            "program": "chaba-ci",
            "priority": "high",
            "tags": ["ops", "jobs", "chronic", "job-health-sweep",
                     host],
            "brief": ("Automated chronic-failure pin (scripts/ops/"
                      "job-health-sweep.py, card fleet-jobs-chronic-"
                      "failure-triage): this job has been failing "
                      ">7d or >=20 consecutive activations and keeps "
                      "getting drowned in the per-host "
                      "job-auto-health triage card. Fix on the host; "
                      "the pin auto-closes when the job recovers."),
            "note": (f"{key} on {host} chronic: {streak}. Generated "
                     "by job-health-sweep — do not dispatch."),
            "help": ("Investigate on the host: `journalctl --user -u "
                     "<job>.service -n 100` for the failure tail, "
                     "`systemctl --user list-timers` / `is-enabled "
                     "<job>.timer` for never-fires cases, and "
                     "`systemctl --user cat <job>.service` for unit "
                     "drift. Declared set: docs/ssot/infrastructure/"
                     "ssot.jobs.yml host: " + host + "."),
            "text": "auto-card from job-health-sweep chronic pin",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok or "already exists" in msg:
            ent["chronic_ping"] = today[:10]
            comment(cid, f"[job-health-sweep] CHRONIC pin: {key} on "
                         f"{host} — {streak}")
        else:
            sys.stderr.write(
                f"job-health-sweep: chronic pin create failed: {msg}\n")
        return
    if exists == "done":
        # a human/auto close does not retire the pin — a still-chronic
        # job reopens it rather than going silently green
        ok, msg = post("/action", {"id": cid, "do": "move",
                                   "column": "review", "from": "chaba"})
        if ok:
            ent["chronic_ping"] = today[:10]
            comment(cid, f"[job-health-sweep] CHRONIC pin reopened — "
                         f"{key} on {host} still failing ({streak})")
        else:
            sys.stderr.write(
                f"job-health-sweep: chronic pin reopen failed: {msg}\n")
        return
    # open — daily refresh keeps the streak/age current on the pin
    rid = f"jhs-chronic-{host}-{cid}-{today[:10]}"
    if comment(cid, f"[job-health-sweep] CHRONIC pin — {key} on "
                    f"{host} still failing: {streak}", req=rid):
        ent["chronic_ping"] = today[:10]


def chronic_unpin_card(host: str, key: str, ent: dict) -> None:
    """Close the pin card when the job recovers or drops below the
    chronic threshold. Keeps the flag on board errors so the close
    retries next tick instead of orphaning an open pin."""
    cid = ent.get("chronic_card")
    if not cid:
        return
    exists, _det = card_exists(cid)
    if exists == "error":
        return                     # board unreachable — retry next tick
    if exists == "open":
        ok, msg = post("/action", {"id": cid, "do": "close",
                                   "from": "chaba"})
        if not ok:
            sys.stderr.write(
                f"job-health-sweep: chronic unpin {cid} failed: {msg}\n")
            return
        comment(cid, f"[job-health-sweep] chronic pin closed — {key} "
                     f"on {host} recovered / no longer chronic.")
    ent.pop("chronic_card", None)
    ent.pop("chronic_ping", None)


def run_sweep(host: str, jobs: list[dict], since: str,
              no_alert: bool = False, workers: int = 8) -> int:
    card_id = f"job-auto-health-{host.replace('_', '-')}"
    verdicts, probe_errors = evaluate(jobs, since, workers=workers)

    # undeclared installed units -> pseudo-verdicts
    declared_ids = {j["id"] for j in jobs}
    for jid, files in undeclared_units(declared_ids).items():
        verdicts[f"unit:{jid}"] = {
            "id": f"unit:{jid}", "name": f"undeclared unit {jid}",
            "unit": ",".join(files),
            "reasons": ["undeclared-job-unit: installed on this host but "
                        "not declared for it in ssot.jobs.yml "
                        "(stale unit / host-move drift)"],
            "consec": 0, "fails": 0, "successes": 0, "attempts": 0,
            "entries": 0, "oldest_ts": 0, "last_fail_ts": 0,
            "last_error": "",
        }

    # journal/systemd probe failures are sweep-level blindness, not a
    # per-job failure claim — one pseudo-verdict keeps them visible on
    # the card without crying wolf on every job at once.
    if probe_errors:
        verdicts["sweep:probes"] = {
            "id": "job-health-sweep", "name": "sweep probe errors",
            "unit": "-",
            "reasons": [f"probe-errors:{len(probe_errors)} unit(s) "
                        "unreadable — sweep blind for them: "
                        + "; ".join(probe_errors[:5])],
            "consec": 0, "fails": 0, "successes": 0, "attempts": 0,
            "entries": 0, "oldest_ts": 0, "last_fail_ts": 0,
            "last_error": "",
        }

    failing = {k: v for k, v in verdicts.items() if v["reasons"]}
    st = load_state()
    st_jobs = st.setdefault("jobs", {})
    # snapshot pre-run states — the daily summary must not double-post
    # in the same run that files brand-new failure comments.
    was_failing = {k for k in failing
                   if st_jobs.get(k, {}).get("state") == "failing"}
    now = time.time()
    today = now_iso()

    # ---- print verdicts
    for k, v in sorted(verdicts.items()):
        tag = "FAIL" if v["reasons"] else "ok  "
        line = f"{tag} {k}: {'; '.join(v['reasons']) or 'green'}"
        if v.get("attempts"):
            line += (f" [attempts={v['attempts']} ok={v['successes']}"
                     f" consec={v['consec']}]")
        print(line)
    for e in probe_errors:
        print(f"WARN {e}", file=sys.stderr)

    if not failing:
        print(f"job-health-sweep: {host} green — {len(verdicts)} job(s) "
              f"checked, 0 failing")
        # recovery handled below via state diff; no card writes needed
        # unless a card is still open.

    if no_alert:
        print("job-health-sweep: --no-alert, board writes skipped")
        return 0

    # ---- board writes
    exists, detail = card_exists(card_id)
    if exists == "error":
        sys.stderr.write(
            f"job-health-sweep: card probe failed ({detail}) — "
            "comments may not land this run\n")

    card_open = ensure_card(card_id, host, failing, exists) \
        if failing else (exists == "open")

    posted = {"new": 0, "summary": 0, "recovered": 0}

    def sync_job_state(key: str, v: dict, state: str) -> None:
        ent = st_jobs.setdefault(key, {})
        ent.update({
            "state": state,
            "reasons": list(v.get("reasons") or []),
            "consec": v.get("consec", 0),
            "attempts": v.get("attempts", 0),
            "successes": v.get("successes", 0),
            "last_error": v.get("last_error", ""),
            "updated": today,
        })
        if state == "failing" and not ent.get("first_seen"):
            ent["first_seen"] = today
        if state == "ok":
            ent.pop("first_seen", None)

    if card_open:
        # --- new failures: per-job comment (batched when a flood)
        # request_id carries the episode counter — stable across a
        # lost-response retry (dedupes) but unique per fail/recover
        # episode (a same-day relapse still comments).
        new_keys = [k for k in failing
                    if st_jobs.get(k, {}).get("state") != "failing"]
        if new_keys:
            req_keys = sorted(new_keys)
            if len(new_keys) <= MAX_COMMENT_JOBS:
                for k in req_keys:
                    v = failing[k]
                    ep = int(st_jobs.get(k, {}).get("episode", 0))
                    rid = f"jhs-{host}-{k}-new-e{ep}"
                    text = (f"[job-health-sweep] NEW failure on {host}: "
                            f"{fmt_verdict(v, host)}")
                    if comment(card_id, text, req=rid):
                        sync_job_state(k, v, "failing")
                        st_jobs[k]["episode"] = ep + 1
                        posted["new"] += 1
            else:
                # flood path: chunk short one-liners under the 500-char
                # comment cap; each chunk syncs only its own keys so a
                # failed chunk retries next run without duplicating
                # the chunks that already landed.
                chunks, cur_keys, cur = [], [], ""
                for k in req_keys:
                    line = f"- {fmt_verdict_short(failing[k])}\n"
                    if cur and len(cur) + len(line) > 400:
                        chunks.append((cur_keys, cur))
                        cur_keys, cur = [], ""
                    cur += line
                    cur_keys.append(k)
                if cur:
                    chunks.append((cur_keys, cur))
                total = len(chunks)
                for i, (keys, body_txt) in enumerate(chunks):
                    rid = (f"jhs-{host}-newbatch-{today[:10]}"
                           f"-{i}")
                    head = (f"[job-health-sweep] {len(new_keys)} NEW "
                            f"failures on {host} ({i + 1}/{total}):\n")
                    if comment(card_id, head + body_txt, req=rid):
                        for k in keys:
                            ep = int(st_jobs.get(k, {}).get(
                                "episode", 0))
                            sync_job_state(k, failing[k], "failing")
                            st_jobs[k]["episode"] = ep + 1
                        posted["new"] += len(keys)

        # --- still-failing daily summary. Anchored on the OLDEST
        # first_seen among currently-failing jobs so the first digest
        # lands ~20h into an episode — not on the run right after the
        # new-failure comments — then repeats every SUMMARY_EVERY_S.
        last_sum = _parse_ts(str(st.get("last_summary") or ""))
        oldest_seen = min(
            (_parse_ts(str(st_jobs.get(k, {}).get("first_seen") or ""))
             for k in failing), default=0.0)
        if failing and was_failing \
                and now - oldest_seen > SUMMARY_EVERY_S \
                and now - last_sum > SUMMARY_EVERY_S:
            lines = []
            for k in sorted(failing):
                v = failing[k]
                ent = st_jobs.get(k, {})
                since_s = ent.get("first_seen") or today[:10]
                lines.append(
                    f"- {v['id']}: {', '.join(v['reasons'])} "
                    f"(consec={v.get('consec', 0)}, "
                    f"failing since {since_s[:10]})")
            rid = f"jhs-{host}-summary-{today[:10]}"
            text = (f"[job-health-sweep] still-failing summary on "
                    f"{host} ({len(failing)} job(s)):\n"
                    + "\n".join(lines[:25]))
            if comment(card_id, text, req=rid):
                st["last_summary"] = today
                posted["summary"] = 1

    # --- state freshen: continuing failures only synced at flip time,
    # so consec/last_error/updated froze for the whole episode —
    # fleet-status.py renders this file and understated streaks
    # (card fleet-jobs-chronic-failure-triage). Guarded on
    # state=='failing' so unannounced new failures still retry as new.
    for k, v in failing.items():
        if (st_jobs.get(k) or {}).get("state") == "failing":
            sync_job_state(k, v, "failing")

    # --- chronic pins (card fleet-jobs-chronic-failure-triage):
    # >7d or consec>=20 gets a dedicated job-chronic-* card so chronic
    # offenders can't persist silently inside the per-host blob.
    # Independent of card_open — pins matter even when the blob card
    # is unreachable.
    for k, v in sorted(failing.items()):
        ent = st_jobs.get(k)
        if ent is None:
            continue
        if is_chronic(v, ent, now):
            chronic_pin_card(host, k, v, ent, today)
        elif ent.get("chronic_card"):
            chronic_unpin_card(host, k, ent)

    # --- recovered (only for jobs/units still being evaluated —
    # a job that left the manifest isn't "recovered", it's gone).
    # The state flip is UNCONDITIONAL: the job is verifiably green this
    # run, and a stale 'failing' flag would suppress the next real
    # alert. The courtesy comment is best-effort (card open + api up).
    live = set(verdicts)
    recovered = [k for k, ent in st_jobs.items()
                 if ent.get("state") == "failing"
                 and k not in failing and k in live]
    for k in sorted(recovered):
        old = st_jobs.get(k, {})
        ep = int(old.get("episode", 0))
        rid = f"jhs-{host}-{k}-rec-e{ep}"
        text = (f"[job-health-sweep] RECOVERED on {host}: {k} — "
                f"was failing ({'; '.join(old.get('reasons') or [])})"
                ", now green.")
        ok = comment(card_id, text, req=rid) if card_open else False
        sync_job_state(k, {"reasons": [], "consec": 0,
                           "attempts": 0, "successes": 0,
                           "last_error": ""}, "ok")
        chronic_unpin_card(host, k, st_jobs.get(k, {}))
        if ok:
            posted["recovered"] += 1

    # prune state for evaluated-set members that went away entirely —
    # a job that left the manifest isn't "recovered", but its pin card
    # is still moot and must not leak open.
    for k in list(st_jobs):
        if k not in live:
            chronic_unpin_card(host, k, st_jobs.get(k, {}))
            st_jobs.pop(k, None)

    # ---- all-clear -> close the card
    if not failing and exists == "open":
        ok, msg = post("/action", {"id": card_id, "do": "close",
                                   "from": "chaba"})
        if ok:
            print(f"job-health-sweep: card {card_id} auto-closed")
        else:
            sys.stderr.write(
                f"job-health-sweep: auto-close failed: {msg}\n")

    st["last_run"] = today
    st["host"] = host
    st["window"] = since
    save_state(st)

    print(f"job-health-sweep: {host} — {len(failing)} failing / "
          f"{len(verdicts)} checked; comments new={posted['new']} "
          f"summary={posted['summary']} recovered={posted['recovered']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=detect_host())
    ap.add_argument("--manifest", default=str(MANIFEST))
    ap.add_argument("--window", default=WINDOW,
                    help="journalctl --since window (default '7 days ago')")
    ap.add_argument("--no-alert", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    ok, state = user_manager_ok()
    if not ok:
        sys.stderr.write(
            f"job-health-sweep: systemctl --user unavailable "
            f"({state}) — cannot evaluate\n")
        return 1

    try:
        jobs = load_jobs(Path(args.manifest), args.host)
    except Exception as e:
        sys.stderr.write(f"job-health-sweep: manifest read failed: {e}\n")
        return 1
    if not jobs:
        sys.stderr.write(
            f"job-health-sweep: no declared systemd jobs for host "
            f"{args.host!r} in {args.manifest} — nothing to sweep\n")
        return 1

    return run_sweep(args.host, jobs, args.window,
                     no_alert=args.no_alert, workers=args.workers)


if __name__ == "__main__":
    sys.exit(main())
