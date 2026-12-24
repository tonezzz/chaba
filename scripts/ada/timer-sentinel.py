#!/usr/bin/env python3
"""timer-sentinel.py — independent timer watchdog.

Runs under its own systemd timer (timer-sentinel.timer, 10min) — NOT a
chaba-jobs dispatcher job. A watchdog cannot depend on the thing it
watches (OPS-0531: dispatcher silently disabled for 2 days).

Reads the sweep state written by timer-timeline-update.py
(STATE_DIR/state.json), applies suspicion rules, and fires deterministic
kanban cards via board-api:

    timer-alert-<host>-<timer>   per-timer condition
    timer-alert-collector        sweep stale / collector dead
    timer-alert-host-<host>      host newly unreachable

Dedup: an open card with the same id is commented, never duplicated.
Also writes a heartbeat so drift-reconcile can catch a dead sentinel.

Env:
    BOARD_API       default http://127.0.0.1:8787 (loopback on tony-dell)
    TT_STATE_DIR    default ~/.local/share/chaba/timer-timeline
    REPO            default = this checkout root

Usage: timer-sentinel.py [--dry-run] [--inject <spec>]
    --inject disabled:tony-dell:chaba-jobs   synthetic fault for tests
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(os.environ.get("REPO") or Path(__file__).resolve().parents[2])
sys.path.insert(0, str(REPO / "scripts" / "lib"))
try:
    from ssh_route import ssh_run
except ImportError:
    # stale checkout mid-sync — plain ssh, no ProxyJump fallback
    def ssh_run(target, remote, *, opts=None, input=None,
                capture_output=True, text=False, timeout=60):
        remote = [remote] if isinstance(remote, str) else list(remote)
        return subprocess.run(
            ["ssh", *(opts or ["-o", "BatchMode=yes"]), target, *remote],
            input=input, capture_output=capture_output, text=text,
            timeout=timeout)
BOARD_API = os.environ.get("BOARD_API", "http://127.0.0.1:8787").rstrip("/")
STATE_DIR = Path(os.environ.get(
    "TT_STATE_DIR", str(Path.home() / ".local/share/chaba/timer-timeline")))
STATE = STATE_DIR / "state.json"
HEARTBEAT = STATE_DIR / "sentinel-heartbeat.json"
SWEEP_STALE_MIN = 30
# Unarmed-timer floor: a recurring timer with no next elapse on either
# clock only counts once its last trigger is this old (or it never
# fired) — while the triggered oneshot runs, the monotonic elapse is
# recomputed at deactivation and transiently reads empty.
UNARM_STALE_S = 600.0
ACTOR = "devin"  # board-api allowlist: ada|chaba|devin|tony

# Wall-clock budget for board-api work. The unit's TimeoutStartSec is
# 180s (ssot.jobs.yml timer-sentinel timeout:3m); ~85 serial writes at
# up to 30s each can exceed that when board-api writes stall behind
# kanban-commit git locks (OPS-1261: run killed at 180s -> sentinel
# cards itself). Finish gracefully instead: remaining writes are
# idempotent and retried on the next 10min tick.
START = time.monotonic()
BUDGET_SEC = float(os.environ.get("SENTINEL_BUDGET_SEC", "150"))


class BudgetExhausted(Exception):
    pass


def budget_left():
    return BUDGET_SEC - (time.monotonic() - START)

# timers whose silence must always card — the load-bearing ones
CRITICAL = {"chaba-jobs", "kanban-commit", "kanban-dispatch",
            "timer-timeline-update", "timer-sentinel"}

# hosts that are EXPECTED to be off regularly — unreachable ≠ suspicious
OPTIONAL_HOSTS = {"tony-macbook"}


def api(path, payload=None, timeout=30):
    left = budget_left()
    if left < 10:
        raise BudgetExhausted(f"{left:.0f}s of {BUDGET_SEC:.0f}s budget left")
    timeout = min(timeout, left)
    if payload is None:
        return json.load(urllib.request.urlopen(
            f"{BOARD_API}/{path}", timeout=timeout))
    req = urllib.request.Request(
        f"{BOARD_API}/{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def open_cards():
    """open cards as {id: card} — comms included so we can throttle comments."""
    try:
        data = api("cards")
    except Exception:
        return None  # board unreachable — sentinel is blind
    cards = data.get("cards", data) if isinstance(data, dict) else data
    out = {}
    for c in cards:
        col = str(c.get("column") or "").lower()
        if col not in ("done", "closed", "cancelled", "archive"):
            out[str(c.get("id"))] = c
    return out


_TS_RE = re.compile(r"\(\d{2}-\d{2} \d{2}:\d{2}\)")


def _same_condition(card, body):
    """True if the last sentinel comment on `card` reports the same condition
    (timestamps stripped) — throttles '[still suspicious]' noise so a stable
    failure costs one comment instead of one per 10-min tick."""
    for comm in reversed(card.get("comms") or []):
        text = str(comm.get("text") or "")
        if text.startswith("[still suspicious]"):
            last = text[len("[still suspicious]"):].strip()
            return _TS_RE.sub("()", last) == _TS_RE.sub("()", body)
        if text.startswith("[reopened"):
            return False  # a human-visible reopen — always re-report
    return False


def _live_verify(cid, sweep):
    """OPS-1246: confirm a finding's condition is still present LIVE
    before reopening a closed card — never reopen off stale sweep data.
    True = condition confirmed; False = healed; None = inconclusive."""
    if cid == "timer-alert-collector":
        return True  # staleness is measured from state.json each tick
    if cid.startswith("timer-alert-host-"):
        host = cid[len("timer-alert-host-"):]
        try:
            res = ssh_run(
                host, "true",
                opts=["-o", "BatchMode=yes", "-o", "ConnectTimeout=8"],
                capture_output=True, timeout=15)
            return res.returncode != 0
        except Exception:
            return None
    hosts = (set((sweep or {}).get("timers") or {})
             | set(expected_timers()))
    for host in hosts:
        prefix = f"timer-alert-{host}-"
        if not cid.startswith(prefix):
            continue
        name = cid[len(prefix):]
        try:
            res = ssh_run(
                host,
                f"systemctl --user show {name}.service -p Result "
                f"--value; systemctl --user is-enabled {name}.timer",
                opts=["-o", "BatchMode=yes", "-o", "ConnectTimeout=8"],
                capture_output=True, text=True, timeout=15)
        except Exception:
            return None
        if res.returncode != 0:
            return None
        lines = [l.strip() for l in res.stdout.splitlines() if l.strip()]
        result = lines[0] if lines else ""
        enabled = lines[1] if len(lines) > 1 else ""
        if enabled in ("disabled", "masked"):
            return True
        # unarmed wedge: enabled+active reads healthy to is-enabled —
        # confirm against the fresh sweep entry instead of the ssh probe
        tt = (((sweep or {}).get("timers") or {}).get(host) or {})
        if _timer_unarmed(tt.get(name) or {},
                          datetime.now(timezone.utc)):
            return True
        if result in ("failed", "exit-code", "timeout"):
            # OPS-2335: a live exit-code is still contractual when the
            # collector's journal verdict says the newest activation
            # carried an alert marker — don't reopen on it.
            tt = (((sweep or {}).get("timers") or {}).get(host)
                  or {}).get(name) or {}
            if tt.get("alert_exit") is True:
                return False
            return True
        return False
    return None


_JOB_GREEN_JOBS = None


def _job_green_jobs():
    """{(job_id, jobs_host)} for enabled ssot.jobs.yml jobs — every job
    here is systemd-dispatch; emit_run envelopes feed the MDDB job-runs
    plane that kanban-act's job_green check reads. {} on any failure
    (fail closed — no auto_done_when stamps)."""
    global _JOB_GREEN_JOBS
    if _JOB_GREEN_JOBS is not None:
        return _JOB_GREEN_JOBS
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "render_jobs", REPO / "scripts" / "render-jobs.py")
        rj = importlib.util.module_from_spec(spec)
        sys.modules["render_jobs"] = rj
        spec.loader.exec_module(rj)
        man = rj.load_manifest(
            REPO / "docs/ssot/infrastructure/ssot.jobs.yml")
        jobs = set()
        for j in man.get("jobs") or []:
            if not isinstance(j, dict):
                continue
            if j.get("enabled", True) is False:
                continue
            if j.get("dispatch", "systemd") != "systemd":
                continue
            if not j.get("emit_run"):
                continue
            jid = str(j.get("id") or "")
            jhost = str(j.get("host") or "")
            if jid and jhost:
                jobs.add((jid, jhost))
        _JOB_GREEN_JOBS = jobs
    except Exception as e:
        print(f"warn: job_green index unavailable ({e})",
              file=sys.stderr)
        _JOB_GREEN_JOBS = set()
    return _JOB_GREEN_JOBS


_EXPECTED_HOSTS = None


def _expected_hosts():
    """Census host keys (dash-style) — expected_timers() reloads two
    manifests per call, far too heavy for per-finding fire() use."""
    global _EXPECTED_HOSTS
    if _EXPECTED_HOSTS is None:
        try:
            _EXPECTED_HOSTS = set(expected_timers())
        except Exception:
            _EXPECTED_HOSTS = set()
    return _EXPECTED_HOSTS


def _timer_card_key(cid, sweep):
    """(sweep_host, timer_name) for timer-alert-<host>-<name> ids, or
    None. Host names contain dashes, so match against the known host
    set (sweep state + expected census) instead of splitting naively."""
    hosts = (set((sweep or {}).get("timers") or {})
             | set((sweep or {}).get("host_ok") or {})
             | _expected_hosts())
    for host in hosts:
        prefix = f"timer-alert-{host}-"
        if cid.startswith(prefix):
            return host, cid[len(prefix):]
    return None


def _auto_done_when(card_id, sweep):
    """auto_done_when exprs for a timer-alert card — the kanban-act
    backstop (job_green reads the MDDB job-runs plane fed by emit_run
    envelopes) for timers that are declared ssot.jobs.yml jobs. The
    sentinel's own reconcile stays the primary close; this covers the
    cases its conservative sweep-data checks can't verify (OPS-1761
    exit_mono gaps, unreachable-host ambiguity, collector staleness).
    Returns [] when the timer isn't a declared emit_run job — stamping
    an unverifiable job_green would just hold the card in review."""
    jobs = _job_green_jobs()
    if card_id == "timer-alert-collector":
        # the collector IS timer-timeline-update@tony_omen
        return ["job_green:timer-timeline-update@tony_omen"] \
            if ("timer-timeline-update", "tony_omen") in jobs else []
    key = _timer_card_key(card_id, sweep)
    if not key:
        return []
    host, name = key
    # sweep/audit hosts are dash-style, ssot.jobs.yml hosts underscore —
    # the only divergent pair is the workstation duo (tony-dell/omen)
    jhost = host.replace("-", "_")
    if (name, jhost) in jobs:
        return [f"job_green:{name}@{jhost}"]
    return []


def fire(card_id, title, body, dry_run, open_ids, sweep=None):
    """Create card if no open one; else comment on it. One bad fire must
    not kill the remaining findings (board-api stalls are transient —
    the next tick retries; BudgetExhausted aborts the whole sweep)."""
    if open_ids is None:
        print(f"SKIP {card_id}: board unreachable")
        return
    try:
        if card_id in open_ids:
            if _same_condition(open_ids[card_id], body):
                print(f"UNCHANGED {card_id}: {body[:80]}")
                return
            if not dry_run:
                api("comment", {"id": card_id, "from": ACTOR,
                                "text": f"[still suspicious] {body}"})
            print(f"COMMENT {card_id}: {body[:80]}")
            return
        if not dry_run:
            adw = _auto_done_when(card_id, sweep)
            payload = {"id": card_id, "title": title,
                       "column": "backlog", "priority": "high",
                       "from": ACTOR,
                       "tags": ["timer-alert", "auto",
                                "by:timer-sentinel"],
                       "note": body}
            if adw:
                # kanban-act closes the card once the job's run
                # envelopes go green again — producer-side reconcile
                # remains the primary close (card
                # review-heap-tranche-2-machine-alert-producers)
                payload["autonomy"] = "t2"
                payload["auto_done_when"] = adw
            try:
                api("card", payload)
            except urllib.error.HTTPError as e:
                if e.code != 400:
                    raise
                # id exists but closed — reopen ONLY if the condition is
                # still present live; stale sweep data must not respawn
                # just-fixed cards (OPS-1246).
                if _live_verify(card_id, sweep) is not True:
                    print(f"SKIP-REOPEN {card_id}: live check "
                          f"healed/inconclusive")
                    return
                api("action", {"id": card_id, "do": "move",
                               "column": "backlog"})
                adw = _auto_done_when(card_id, sweep)
                if adw:
                    api("card-set", {"id": card_id, "set": {
                        "autonomy": "t2", "auto_done_when": adw}})
                api("comment", {"id": card_id, "from": ACTOR,
                                "text": f"[reopened — condition recurred] {body}"})
                print(f"REOPEN {card_id}: {body[:80]}")
                return
        print(f"CARD {card_id}: {body[:80]}")
    except BudgetExhausted:
        raise
    except Exception as e:
        print(f"warn: fire {card_id} failed ({e})", file=sys.stderr)


def _heal_reason(cid, sweep, sweep_age_min):
    """KNB-0577: return a close reason when the card's condition healed,
    else None. We only close what the latest sweep can actually verify —
    unverifiable stays open for a human."""
    host_ok = (sweep or {}).get("host_ok") or {}
    timers = (sweep or {}).get("timers") or {}
    if cid == "timer-alert-collector":
        if sweep_age_min is not None and sweep_age_min <= SWEEP_STALE_MIN:
            return "collector sweep fresh again"
        return None
    if cid.startswith("timer-alert-host-"):
        host = cid[len("timer-alert-host-"):]
        if host in host_ok and host_ok[host]:
            return "host reachable again"
        return None
    for host, tt in timers.items():
        prefix = f"timer-alert-{host}-"
        if not cid.startswith(prefix):
            continue
        if not host_ok.get(host):
            return None  # host unverified — don't guess
        name = cid[len(prefix):]
        t = tt.get(name)
        if not t:
            return None
        enabled = str(t.get("enabled") or "")
        if enabled in ("disabled", "masked", "missing"):
            return None
        # OPS-2335 / card timer-sentinel-expected-alert-exit-gap: a
        # contractual expected_alert_exit run (collector journal verdict
        # alert_exit=true) is not a failure — the job filed its own
        # alert. failed_now stays true until the next activation, so this
        # must be checked BEFORE the result==success requirement below,
        # which a warn/crit run never meets.
        if t.get("alert_exit") is True:
            return (f"last run contractual alert-exit "
                    f"(exit {t.get('exit') or '?'}) at "
                    f"{t.get('last') or '?'}")
        if not (t.get("result") == "success" and not t.get("failed_now")):
            return None
        # OPS-1761: Result=success is per-boot runtime state — a oneshot
        # that has not run since the last reboot reports the default
        # "success". Only trust it when the collector saw a real service
        # exit this boot (ExecMainExitTimestampMonotonic > 0). Missing
        # field = state.json from a pre-exit_mono collector — unverifiable,
        # stay open rather than risk a false auto-close.
        try:
            exit_mono = int(t.get("exit_mono") or 0)
        except (TypeError, ValueError):
            exit_mono = 0
        if "exit_mono" not in t or exit_mono <= 0:
            return None
        # 2026-12-09 (card mddb-backup-service-starved-by-90min-cap): a
        # fleet-wide state event flipped failed units to Result=success /
        # inactive while PRESERVING ExecMainStatus (e.g. 15=SIGTERM) and
        # exit timestamps — exit_mono alone could not see it. Require the
        # recorded main-process exit status to be 0 as well; a killed or
        # non-zero last exit means the last completed run did NOT succeed,
        # whatever Result currently claims. Missing/non-"0" = unverifiable.
        if str(t.get("exit") or "") != "0":
            return None
        return f"last run result=success at {t.get('last') or '?'}"
    return None


def reconcile(open_ids, sweep, sweep_age_min, findings, dry_run):
    """Close open timer-alert-* cards whose condition healed (KNB-0577)."""
    if not open_ids:
        return 0
    fired = {f[0] for f in findings}
    closed = 0
    for cid in sorted(open_ids):
        if not cid.startswith("timer-alert-") or cid in fired:
            continue
        reason = _heal_reason(cid, sweep, sweep_age_min)
        if not reason:
            continue
        note = f"[auto-resolved] {reason} — closing (timer-sentinel KNB-0577)"
        if not dry_run:
            try:
                api("comment", {"id": cid, "from": ACTOR, "text": note})
                api("action", {"id": cid, "do": "close"})
            except BudgetExhausted:
                print(f"warn: budget exhausted — remaining heals "
                      f"deferred to next tick", file=sys.stderr)
                break
            except Exception as e:
                print(f"warn: close {cid} failed ({e})", file=sys.stderr)
                continue
        print(f"CLOSE {cid}: {reason}")
        closed += 1
    return closed


def _recent(last_us, now, hours=48):
    """A failed Result is sticky — only card it if the last run was
    recent (or the service sits in `failed` right now, handled by the
    caller). Ancient one-off failures shouldn't card forever."""
    if not last_us:
        return False
    age = now.timestamp() - last_us / 1e6
    return age < hours * 3600


def _timer_unarmed(t, now):
    """state.json timer entry showing the OnUnitActiveSec monotonic
    wedge: enabled+active, recurring trigger, no next elapse on either
    clock, service not running, last trigger stale. Mirrors
    timer-timeline-update._unarmed — keep the two in sync."""
    if str(t.get("enabled") or "") != "enabled":
        return False
    if str(t.get("timer_active") or "") != "active":
        return False
    if t.get("recur") is not True:
        return False
    # Armed = realtime elapse, or monotonic elapse still in the future.
    # next_mono_us <= mono_now_us (host CLOCK_MONOTONIC) is past-due —
    # should have fired already, so the timer is wedged even with a
    # nonzero NextElapseUSecMonotonic. mono_now_us=0 (old collector)
    # degrades to "any nonzero monotonic elapse = armed".
    try:
        if float(t.get("next_us") or 0):
            return False
        nxt_mono = float(t.get("next_mono_us") or 0)
        mono_now = float(t.get("mono_now_us") or 0)
    except (TypeError, ValueError):
        return False
    if nxt_mono and (not mono_now or nxt_mono > mono_now):
        return False
    if str(t.get("svc_active") or "") in ("active", "activating",
                                          "reloading"):
        return False
    try:
        last = float(t.get("last_us") or 0)
    except (TypeError, ValueError):
        last = 0.0
    if last and (now.timestamp() - last / 1e6) < UNARM_STALE_S:
        return False
    return True


def _timer_failing(t, now):
    """Sweep-visible failure condition for one timer entry.

    OPS-2335 / card timer-sentinel-expected-alert-exit-gap: jobs declaring
    expected_alert_exit in ssot.jobs.yml exit nonzero BY CONTRACT on
    warn/crit — they file their own alert — so the collector's journal
    verdict (state.json t["alert_exit"]) suppresses the finding. A
    nonzero exit WITHOUT the marker keeps alert_exit=False and still
    fails; an absent verdict (old collector / undeclared job) keeps the
    legacy behavior."""
    if t.get("alert_exit") is True:
        return False
    return bool(t.get("failed_now") or (
        t.get("result") in ("failed", "exit-code", "timeout")
        and _recent(t.get("last_us"), now)))


def expected_timers():
    """{host: {timer_name: expected_state}} from audit census, with
    ssot.jobs.yml-derived job timers merged in (AUD-1673) — a declared
    job timer that is disabled/missing is a real finding, not invisible."""
    try:
        import yaml
        doc = yaml.safe_load(
            (REPO / "docs/ssot/infrastructure/ssot.audit.hosts.yml")
            .read_text()) or {}
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "render_jobs",
                REPO / "scripts" / "render-jobs.py")
            rj = importlib.util.module_from_spec(spec)
            sys.modules["render_jobs"] = rj
            spec.loader.exec_module(rj)
            doc = rj.merge_expected_services(
                doc, rj.load_manifest(
                    REPO / "docs/ssot/infrastructure/ssot.jobs.yml"))
        except Exception as e:
            print(f"warn: job-derived census merge skipped ({e})",
                  file=sys.stderr)
        out = {}
        for host, blk in (doc.get("hosts") or {}).items():
            for e in (blk.get("expected_services") or []):
                name = str(e.get("name") or "")
                if name.endswith(".timer"):
                    out.setdefault(host, {})[name[:-6]] = str(
                        e.get("expected_state") or "active")
        return out
    except Exception as e:
        print(f"warn: audit census unreadable ({e})", file=sys.stderr)
        return {}


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--inject", metavar="KIND:HOST:TIMER",
                    help="synthetic condition for verification")
    args = ap.parse_args()

    now = datetime.now(timezone.utc)
    findings = []

    # --- load sweep state ---
    sweep = None
    sweep_age_min = None
    if STATE.exists():
        try:
            sweep = json.loads(STATE.read_text())
            ts = datetime.fromisoformat(sweep["ts"])
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            sweep_age_min = (now - ts).total_seconds() / 60
        except Exception as e:
            findings.append(("timer-alert-collector",
                             "Timer timeline collector state unreadable",
                             f"state.json parse failed: {e}"))
    if sweep is None or sweep_age_min is None or \
            sweep_age_min > SWEEP_STALE_MIN:
        age = ("never ran" if sweep is None
               else f"{sweep_age_min:.0f}min ago")
        findings.append((
            "timer-alert-collector",
            "Timer timeline sweep stale — collector may be dead",
            f"Last successful sweep {age} (threshold {SWEEP_STALE_MIN}min). "
            f"Check chaba-timer-timeline.timer and "
            f"scripts/ada/timer-timeline-update.py on tony-dell."))

    expected = expected_timers()

    # OPS-1246: stale sweep data describes a world that may no longer
    # exist — only the collector-stale finding may fire from it; per-
    # timer/host findings and heal-checks require a fresh sweep.
    sweep_fresh = (sweep is not None and sweep_age_min is not None
                   and sweep_age_min <= SWEEP_STALE_MIN)

    if sweep and sweep_fresh:
        host_ok = sweep.get("host_ok") or {}
        timers = sweep.get("timers") or {}
        for host, ok in host_ok.items():
            if not ok and host not in OPTIONAL_HOSTS:
                findings.append((
                    f"timer-alert-host-{host}",
                    f"Timer sweep cannot reach {host}",
                    f"{host} unreachable in the 15min timer sweep — "
                    f"timers there are unobserved (this is host-down or "
                    f"ssh-fail, not a timer failure)."))
        for host, tt in timers.items():
            for name, t in tt.items():
                cid = f"timer-alert-{host}-{name}"[:120]
                exp = (expected.get(host) or {}).get(name)
                enabled = str(t.get("enabled") or "")
                crit = name in CRITICAL or exp == "active"
                if enabled in ("disabled", "masked") and crit:
                    findings.append((
                        cid, f"Timer {name} on {host} disabled",
                        f"`{name}.timer` on `{host}` is {enabled} but "
                        f"expected active (audit census / critical list). "
                        f"Deliberate? If not: `systemctl --user enable "
                        f"--now {name}.timer`. See CMS `timer-timeline`."))
                elif enabled == "missing" and exp:
                    findings.append((
                        cid, f"Timer {name} on {host} missing",
                        f"`{name}.timer` on `{host}` declared in audit "
                        f"census but unit is absent. See CMS "
                        f"`timer-timeline`."))
                if _timer_failing(t, now):
                    when = t.get("last") or "?"
                    findings.append((
                        cid, f"Timer {name} on {host} failing",
                        f"Last run ({when}) of `{name}.service` on "
                        f"`{host}` result={t.get('result')} — "
                        f"investigate journal: `journalctl --user -u "
                        f"{name}.service` on the host. See CMS "
                        f"`timer-timeline-{host}`."))
                if _timer_unarmed(t, now):
                    # ada-flood-news@con01 2026-12-22: rendered every:
                    # job's monotonic elapse dropped on unit re-render —
                    # enabled+active to every health check, Trigger:n/a,
                    # zero runs for 2d. systemd does not persist
                    # OnUnitActiveSec elapses across daemon-reload.
                    findings.append((
                        cid,
                        f"Timer {name} on {host} unarmed — no next elapse",
                        f"`{name}.timer` on `{host}` is enabled+active "
                        f"but has NO next elapse on either clock "
                        f"(active-elapsed / Trigger:n/a) — last trigger "
                        f"{t.get('last') or 'never'}. Fix: "
                        f"`systemctl --user restart {name}.timer` on the "
                        f"host (jobs-units-converge re-arms these on its "
                        f"next apply). See CMS `timer-timeline-{host}`."))

    # synthetic fault for verification runs
    if args.inject:
        kind, host, name = args.inject.split(":", 2)
        cid = f"timer-alert-{host}-{name}"[:120]
        findings.append((cid, f"[synthetic] {kind} {name} on {host}",
                         f"Injected test condition: {kind}. This card "
                         f"proves the sentinel pipeline works; close it."))

    open_ids = open_cards()
    # Heal FIRST: reconcile is cheap, idempotent, and more valuable than
    # comment noise — when the write budget runs out mid-tick, heals must
    # already have landed (2026-11-12: 33 findings starved reconcile to 0).
    healed = reconcile(open_ids, sweep if sweep_fresh else None,
                       sweep_age_min, findings, args.dry_run)

    try:
        for cid, title, body in findings:
            fire(cid, title, body, args.dry_run, open_ids, sweep)
    except BudgetExhausted as e:
        print(f"warn: {e} — remaining fires deferred to next tick",
              file=sys.stderr)

    print(f"timer-sentinel: {healed} cards auto-closed")

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    HEARTBEAT.write_text(json.dumps({
        "at": now.isoformat(timespec="seconds"),
        "findings": len(findings),
        "sweep_age_min": sweep_age_min,
        "cards_fired": [f[0] for f in findings],
    }, indent=1))
    print(f"timer-sentinel: {len(findings)} findings, "
          f"sweep_age={sweep_age_min and round(sweep_age_min)}min")
    return 0


if __name__ == "__main__":
    sys.exit(main())
