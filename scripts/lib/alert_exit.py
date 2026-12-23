#!/usr/bin/env python3
"""alert_exit.py — the expected_alert_exit contract, shared.

ssot.jobs.yml `expected_alert_exit: true` declares that a job's nonzero
exit is its alerting contract (warn/crit findings), not a broken
activation — but ONLY when the run emitted one of ALERT_EXIT_MARKERS on
stdout, i.e. the job filed / dedup-muted / silently recovered its own
alert through the real alert lane. A nonzero exit WITHOUT a marker is
still a failure, and a job that declares the flag but has no alert lane
(e.g. nlm-queue-watch — read-only checker, exit code IS the signal)
keeps alerting: the verdict stays False and both watchdogs treat the
run as failed.

Consumers:
  - scripts/ops/job-health-sweep.py       per-host journal streaks
  - scripts/ada/timer-timeline-update.py  fleet collector -> state.json
  - scripts/ada/timer-sentinel.py         suspicion / _live_verify / heal

Card timer-sentinel-expected-alert-exit-gap (OPS-2335, 2026-12-14): the
marker list used to live only inside job-health-sweep, so the
timer-timeline collector + sentinel pair kept re-alerting contractual
warn/crit exits every run (aihub-credit-usage-sweep reopened its
card 4x in 9 days).
"""
from __future__ import annotations

from pathlib import Path

# Substrings a job prints on stdout when it has handled its own alert —
# filed / dedup-muted / silent-recovery / all-clear. job-health-sweep's
# journal --grep and the collector's per-unit journal fetch both key on
# these; the emitting scripts (retry-storm-watch, aihub-credit-usage-
# sweep, ...) must keep printing them verbatim.
ALERT_EXIT_MARKERS = (
    "alert filed:", "alert muted", "recovered (silent)", "ok — checks=",
)

# journalctl --grep ERE fragment matching the lifecycle + marker lines
# alert_exit_ok() consumes. {unit} is the dot-escaped service name
# ("foo\\.service"); callers substitute per unit via alert_exit_grep().
ALERT_EXIT_GREP = (
    r"^(Starting|Started|Finished|Failed to start) {unit}"
    r"|{unit}: (Deactivated successfully|Succeeded|Failed with result)"
    r"|alert filed:|alert muted|recovered \(silent\)|ok — checks=")


def alert_exit_grep(unit: str) -> str:
    """journalctl --grep pattern for one unit's alert-exit evidence."""
    return ALERT_EXIT_GREP.format(unit=unit.replace(".", "\\."))


def alert_exit_ok(unit: str, events: list) -> bool:
    """Newest activation completed via the watcher's alert-exit contract.

    `events` are (ts_us, message) pairs oldest->newest, as parsed from
    `journalctl -o json`. Scans only the tail after the latest
    Starting/Started marker, so an older alert cannot mask a newer
    crash. Callers gate this on the job's `expected_alert_exit` SSOT
    declaration.
    """
    last_start = -1
    for i, (_ts, msg) in enumerate(events):
        if msg.startswith(f"Starting {unit}") or \
                msg.startswith(f"Started {unit}"):
            last_start = i
    if last_start < 0:
        return False
    tail = [msg for _ts, msg in events[last_start + 1:]]
    return any(marker in line
               for line in tail
               for marker in ALERT_EXIT_MARKERS)


def host_key(host: str) -> str:
    """ssot.jobs.yml host id -> fleet/collector host key.

    The manifests disagree on separators for the workstation pair
    (tony_dell -> tony-dell, tony_omen -> tony-omen); every other key is
    identical. Same rule as render-jobs.audit_host_key."""
    return host.replace("_", "-")


def expected_alert_exit_jobs(manifest_path) -> dict:
    """{host_key: {job_id: job}} for enabled dispatch:systemd jobs that
    declare expected_alert_exit — the units whose nonzero exits are
    contractual when the newest activation emitted an alert marker."""
    import yaml
    man = yaml.safe_load(Path(manifest_path).read_text()) or {}
    out = {}
    for j in man.get("jobs", []):
        if not j.get("expected_alert_exit"):
            continue
        if j.get("dispatch") != "systemd" or not j.get("enabled", True):
            continue
        jid = str(j.get("id") or "")
        if not jid:
            continue
        out.setdefault(host_key(str(j.get("host") or "")), {})[jid] = j
    return out
