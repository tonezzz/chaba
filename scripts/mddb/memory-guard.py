#!/usr/bin/env python3
"""mddb memory guard — restart a service pinned above ~90% of MemoryHigh.

Card restart-cadence-evidence-2026-12 (OPS-3039), recommendation D2:
mddb-ops sat ABOVE MemoryHigh ~12h after its 04:30 restart and wedged
2026-12-22; leader and cms have both touched their MemoryHigh peaks
since boot. memory.peak is since-boot only, so a threshold guard on
memory.current/memory.high is the cheap condition-based complement to
the fixed cadences (mddb-ops-daily-restart 6h, weekly mddb-restart,
cms-wedge-watchdog for write wedges).

Runs as mddb-memory-guard.timer (every 10min) on idc03. For each service
it reads the user-slice cgroup memory.current + memory.high; when
current > GUARD_FRAC * high it increments a per-service streak in the
state file, and after GUARD_SAMPLES consecutive over-threshold samples
(default 3 = ~30min sustained) it restarts THAT service only.

Gates (same contract as ops-daily-restart.sh / restart-with-health.sh /
cms-wedge-watchdog.py):
  * skip everything while mddb-backup.service is active/activating/
    reloading (a restart mid-pull corrupts the backup window);
  * skip a service whose unit is activating/reloading (bbolt replay +
    vector rebuild ~1-3min would read as a fresh wedge);
  * per-service restart budget GUARD_MAX_PER_DAY (default 2/24h) so a
    genuinely leaking build cannot restart-loop;
  * for mddb-ops also skip while the compaction maintenance flag is
    fresh (<6h) or a standalone prune/drain runs — same checks as
    ops-daily-restart.sh.
Post-restart it polls the service health port for up to
GUARD_HEALTH_WAIT_S seconds and exits nonzero on failure (the job-run
record + timer-alert surface it).

Dry run: GUARD_DRY_RUN=1 prints decisions, never restarts.
Env overrides: GUARD_FRAC, GUARD_SAMPLES, GUARD_MAX_PER_DAY,
GUARD_STATE, GUARD_HEALTH_WAIT_S, GUARD_SERVICES (comma list),
GUARD_HOST (health base URL, default http://100.102.134.91),
GUARD_BACKUP_UNIT, GUARD_MAINT_FLAG.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

# service -> (cgroup unit name, health port). mddb-panel is excluded: the
# live panel is the idc02 node dashboard, and no :port health endpoint is
# declared for a idc03 mddb-panel cgroup — restart-with-health.sh still
# lists the unit, but an unverified restart target is worse than none.
SERVICES = {
    "mddb": ("mddb.service", 11023),
    "mddb-ops": ("mddb-ops.service", 11026),
    "mddb-cms": ("mddb-cms.service", 11027),
}
CGROUP = ("/sys/fs/cgroup/user.slice/user-{uid}.slice/"
          "user@{uid}.service/app.slice/{svc}.service")
DEFAULT_STATE = os.path.expanduser("~/var/chaba/state/mddb-memory-guard.json")


def env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def read_mb(path):
    try:
        raw = open(path).read().strip()
    except OSError:
        return None
    if raw == "max":
        return None
    try:
        return int(raw) / 1048576
    except ValueError:
        return None


def unit_state(unit):
    """systemctl --user is-active -> active|activating|inactive|..."""
    try:
        out = subprocess.run(
            ["systemctl", "--user", "is-active", unit],
            capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def backup_running():
    unit = os.environ.get("GUARD_BACKUP_UNIT", "mddb-backup.service")
    return unit_state(unit) in ("active", "activating", "reloading")


def maint_active():
    """mddb-ops compaction flag fresh <6h, or standalone prune/drain."""
    flag = os.environ.get(
        "GUARD_MAINT_FLAG",
        "/home/tony/.local/state/mddb-ops-maintenance/active")
    try:
        if time.time() - os.stat(flag).st_mtime < 6 * 3600:
            return True
    except OSError:
        pass
    try:
        out = subprocess.run(
            ["pgrep", "-f", r"prune-old-docs\.py|host-logs-drain\.py"],
            capture_output=True, timeout=10)
        return out.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def load_state(path):
    try:
        with open(path) as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(path, state):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh)
    os.replace(tmp, path)


def restarts_last_24h(entry):
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    return [t for t in entry.get("restarts", []) if t >= cutoff]


def health_ok(host, port, wait_s):
    url = f"{host}:{port}/health"
    deadline = time.time() + wait_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(3)
    return False


def main():
    dry = os.environ.get("GUARD_DRY_RUN") == "1"
    frac = env_float("GUARD_FRAC", 0.90)
    need = env_int("GUARD_SAMPLES", 3)
    max_day = env_int("GUARD_MAX_PER_DAY", 2)
    wait_s = env_int("GUARD_HEALTH_WAIT_S", 120)
    host = os.environ.get("GUARD_HOST", "http://100.102.134.91")
    state_path = os.environ.get("GUARD_STATE", DEFAULT_STATE)
    only = {s.strip() for s in
            os.environ.get("GUARD_SERVICES", "").split(",") if s.strip()}

    uid = os.getuid()
    state = load_state(state_path)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rc = 0

    if backup_running():
        print("backup-running; guard idle")
        return 0

    for svc, (unit, port) in SERVICES.items():
        if only and svc not in only:
            continue
        base = CGROUP.format(uid=uid, svc=svc)
        current = read_mb(f"{base}/memory.current")
        high = read_mb(f"{base}/memory.high")
        entry = state.setdefault(svc, {"streak": 0, "restarts": []})
        if current is None:
            entry["streak"] = 0
            continue
        over = high is not None and current > frac * high
        if not over:
            if entry.get("streak"):
                print(f"{svc}: back under threshold "
                      f"({current:.0f}M <= {frac:.0%} of {high:.0f}M)")
            entry["streak"] = 0
            continue

        streak = entry.get("streak", 0) + 1
        entry["streak"] = streak
        print(f"{svc}: {current:.0f}M > {frac:.0%} of MemoryHigh "
              f"{high:.0f}M (streak {streak}/{need})")
        if streak < need:
            continue

        recent = restarts_last_24h(entry)
        if len(recent) >= max_day:
            print(f"{svc}: restart budget exhausted "
                  f"({len(recent)}/{max_day} in 24h); streak holds, "
                  "no restart")
            continue
        if svc == "mddb-ops" and maint_active():
            print("mddb-ops: maintenance flag/prune active; restart deferred")
            continue
        ustate = unit_state(unit)
        if ustate in ("activating", "reloading"):
            print(f"{svc}: unit {ustate}; restart deferred")
            continue

        entry["streak"] = 0
        if dry:
            print(f"{svc}: DRY-RUN would restart {unit} "
                  f"({current:.0f}M > {frac:.0%} of {high:.0f}M)")
            continue
        print(f"{svc}: restarting {unit} at {current:.0f}M "
              f"({frac:.0%} of {high:.0f}M, streak {streak})")
        subprocess.run(["systemctl", "--user", "restart", unit],
                       check=True, timeout=60)
        entry.setdefault("restarts", []).append(now)
        if health_ok(host, port, wait_s):
            print(f"{svc}: healthy on :{port} after restart")
        else:
            print(f"{svc}: health FAILED on :{port} after restart",
                  file=sys.stderr)
            rc = 1

    if not dry:
        save_state(state_path, state)
    return rc


if __name__ == "__main__":
    sys.exit(main())
