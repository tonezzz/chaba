#!/usr/bin/env python3
"""Fail-closed admission snapshot for the opportunistic KK-Mac LLM lane.

The heartbeat is the availability signal; this helper deliberately does not
submit work or keep KK-Mac alive. Callers can use the JSON result to choose
KK-Mac for bounded, read-only tasks and fall back immediately when the node
is absent or unhealthy.

Cool-down state limitation (documented, not a silent divergence): the
sticky hold lives in a per-host cache file (plus an in-process fallback
when that file is unwritable). Every caller on a given host shares that
file, but there is NO cross-host ledger — a gateway shim, a runner and
the on-host worker each enforce their own hold with their own clock. This
is fail-safe (each can only delay re-admission) but not globally uniform;
a shared ledger would need a new write surface and is out of scope here.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

# After a thermal deny, hold the lane closed until the node has visibly
# cooled past this point. Without hysteresis a 54.9C reading admits a burst
# of embed/chat work that immediately reheats the GPU past 55C again.
# The approved recovery point is 48C (7C below the 55C hold) plus a minimum
# cool-down, so a brief dip cannot open the gate before the SoC has settled.
TEMP_STATE_PATH = os.environ.get(
    "KK_ADMISSION_TEMP_STATE",
    os.path.expanduser("~/.cache/kk-mac-admission/temp-state.json"))


def _env_float(name: str, default: float) -> tuple[float, bool]:
    """Parse an operator override without crashing import. A bad value
    returns the safe default AND an invalid flag — callers must fail
    closed, never fall back to a value that could admit a hot node."""
    try:
        value = float(os.environ.get(name, str(default)))
        return value, math.isfinite(value)
    except (TypeError, ValueError):
        return float(default), False


TEMP_RESUME_C, _RESUME_ENV_OK = _env_float("KK_ADMISSION_RESUME_C", 48.0)
THERMAL_COOLDOWN_S, _COOLDOWN_ENV_OK = _env_float(
    "KK_ADMISSION_COOLDOWN_S", 300.0)
THERMAL_ENV_INVALID = not (_RESUME_ENV_OK and _COOLDOWN_ENV_OK)
# Explicit, operator-controlled escape hatches. Never enabled implicitly:
# an unknown temperature on the off-host heartbeat path denies by default.
THERMAL_OPT_OUT = os.environ.get(
    "KK_ADMISSION_THERMAL_OPT_OUT", "0").strip().lower() in (
        "1", "true", "yes", "on")
ALLOW_UNKNOWN_TEMP = os.environ.get(
    "KK_ADMISSION_ALLOW_UNKNOWN_TEMP", "0").strip().lower() in (
        "1", "true", "yes", "on")
THERMAL_REASONS = frozenset({"temp_high", "temp_cooldown", "temp_unknown",
                             "thermal_config_invalid"})


def _flag(explicit: bool | None, env_default: bool) -> bool:
    return env_default if explicit is None else bool(explicit)


def _thermal_config(max_temp_c: float, resume_temp_c: float,
                    min_cooldown_s: float) -> tuple[float, float, bool]:
    """(safe resume, safe cooldown, invalid) — a resume point above the
    hold or a negative cooldown is clamped and flagged so the caller can
    deny with `thermal_config_invalid` while still applying the 55C gate."""
    try:
        hi = float(max_temp_c)
        resume = float(resume_temp_c)
        cooldown = float(min_cooldown_s)
        valid = (math.isfinite(hi) and math.isfinite(resume)
                 and math.isfinite(cooldown)
                 and resume <= hi and cooldown >= 0)
    except (TypeError, ValueError):
        hi, resume, cooldown = 55.0, 48.0, 300.0
        valid = False
    return min(resume, hi), max(cooldown, 0.0), (not valid
                                                 or THERMAL_ENV_INVALID)


def _search(url: str) -> list[dict]:
    req = urllib.request.Request(
        url.rstrip("/") + "/search",
        data=json.dumps({
            "collection": "ada-nest-heartbeats",
            "query": "",
            "limit": 100,
        }).encode(),
        headers={"content-type": "application/json"},
        method="POST",
    )
    # idc03's mddb (:11026) spikes past the 15s socket timeout under load —
    # one retry absorbs transient slowness; a still-down MDDB fails fast
    # enough for the broker's 5min cadence either way.
    last_err = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                value = json.load(response)
            return value if isinstance(value, list) else []
        except (TimeoutError, urllib.error.URLError) as e:
            last_err = e
            if attempt == 0:
                time.sleep(2)
    raise last_err


def _parse(doc: dict) -> dict | None:
    try:
        body = json.loads(doc.get("contentMd", "{}"))
    except (TypeError, json.JSONDecodeError):
        return None
    return body if isinstance(body, dict) else None


def _ssh_load(host: str) -> float | None:
    """Read-only fallback while older installed heartbeats lack load_1m."""
    try:
        result = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
             host, "sysctl -n vm.loadavg 2>/dev/null"],
            capture_output=True,
            text=True,
            timeout=12,
        )
        if result.returncode:
            return None
        match = re.search(r"\d+(?:\.\d+)?", result.stdout)
        return float(match.group(0)) if match else None
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def load_gate_limit(*, max_load_1m: float, max_load_per_core: float,
                    cpu_cores: float | None = None) -> tuple[float, float]:
    """Effective load ceiling and the core count it was derived from.

    The old gate used an absolute load of 4.0. On KK-Mac's 14-core box
    that is 0.29/core, so the lane denied nearly every minute while the
    box was merely busy with its own llama-server. When the node reports
    a core count, scale the ceiling per core; without one keep the
    absolute ceiling so an unknown host still fails closed.
    """
    try:
        cores = float(cpu_cores or 0)
    except (TypeError, ValueError):
        cores = 0.0
    if cores > 0:
        return float(max_load_per_core) * cores, cores
    return float(max_load_1m), 0.0


def snapshot(
    *,
    host: str = "KKs-Mac-Studio",
    tailnet_ip: str = "100.108.217.17",
    url: str = "http://100.102.134.91:11026/v1",
    max_age_s: int = 900,
    min_disk_gb: int = 20,
    # Fallback only: used when the heartbeat has no cpu_cores field.
    max_load_1m: float = 4.0,
    max_load_per_core: float = 1.0,
    # Tony 2026-11-09: KK runs hot under load — hold new work at 55C,
    # and do not re-admit until it has cooled to 48C for a bounded
    # cool-down period (hysteresis). thermal_opt_out disables ALL thermal
    # gating; allow_unknown_temp only relaxes the unknown-temperature deny.
    max_temp_c: float = 55.0,
    resume_temp_c: float = TEMP_RESUME_C,
    min_cooldown_s: float = THERMAL_COOLDOWN_S,
    state_path: str | None = None,
    thermal_opt_out: bool | None = None,
    allow_unknown_temp: bool | None = None,
    require_idle: bool = True,
    max_load_pc: float = 1.0,
    now: float | None = None,
    docs: list[dict] | None = None,
    ssh_fallback: bool = True,
) -> dict:
    now = time.time() if now is None else now
    # docs: inject heartbeat docs instead of querying MDDB (tests /
    # simulated heartbeats for the LiteLLM admission shim).
    candidates = [_parse(d) for d in (_search(url) if docs is None else docs)]

    def _ts(x: dict) -> float:
        try:
            raw = x.get("ts")
            if isinstance(raw, (int, float)):
                return float(raw)
            return datetime.fromisoformat(
                str(raw).replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            return 0.0
    body = next((x for x in candidates if x and x.get("host") == host), None)
    identity_alias = False
    if body is None:
        # Older installed Mac heartbeat scripts used the LAN address as the
        # host key (for example "192"). Accept it only when the tailnet IP
        # identifies the expected machine — and when several alias docs
        # exist (renamed host keys accumulate) take the FRESHEST, so a stale
        # shadow doc cannot deny a healthy node.
        alias = [x for x in candidates
                 if x and x.get("tailnet_ip") == tailnet_ip]
        body = max(alias, key=_ts) if alias else None
        identity_alias = body is not None
    result = {
        "host": host,
        "eligible": False,
        "lane": "kk_mac_local",
        "reasons": [],
        "heartbeat_age_s": None,
        "heartbeat_ts": None,
        "ollama_ok": None,
        "disk_free_gb": None,
        "load_1m": None,
        "cpu_cores": None,
        "load_limit": None,
        "identity_alias": identity_alias,
        "node_busy": None,
        "temp_cooling": False,
        "thermal_opt_out": _flag(thermal_opt_out, THERMAL_OPT_OUT),
        "thermal_config_valid": True,
    }
    if not body:
        result["reasons"].append("heartbeat_missing")
        return result
    result["ollama_ok"] = body.get("ollama_ok")
    result["disk_free_gb"] = body.get("disk_free_gb")
    result["load_1m"] = body.get("load_1m")
    try:
        raw_ts = body["ts"]
        if isinstance(raw_ts, (int, float)):
            ts = float(raw_ts)
        else:
            ts = datetime.fromisoformat(
                str(raw_ts).replace("Z", "+00:00")
            ).timestamp()
        result["heartbeat_age_s"] = max(0, round(now - ts, 1))
        result["heartbeat_ts"] = datetime.fromtimestamp(
            ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (KeyError, TypeError, ValueError):
        result["reasons"].append("heartbeat_invalid")
        return result
    if result["heartbeat_age_s"] > max_age_s:
        result["reasons"].append("heartbeat_stale")
    if body.get("ollama_ok") is not True:
        result["reasons"].append("ollama_unhealthy")
    try:
        if float(body.get("disk_free_gb", 0)) < min_disk_gb:
            result["reasons"].append("disk_low")
    except (TypeError, ValueError):
        result["reasons"].append("disk_unknown")
    load = body.get("load_1m")
    # ssh_fallback=False keeps admission callers (the LiteLLM gateway shim)
    # fail-fast — a missing field denies instead of probing a dead node.
    # Probes are also skipped once a deny reason exists: they can only add
    # reasons, never clear them.
    if load is None and ssh_fallback and not result["reasons"]:
        load = _ssh_load(os.environ.get("KK_MAC_SSH_HOST", "kk-mac"))
        if load is not None:
            result["load_1m"] = load
            result["load_source"] = "ssh_read_only_fallback"
    try:
        if load is None:
            raise ValueError("missing load")
        limit, cores = load_gate_limit(
            max_load_1m=max_load_1m,
            max_load_per_core=max_load_per_core,
            cpu_cores=body.get("cpu_cores"),
        )
        result["cpu_cores"] = cores or None
        result["load_limit"] = round(limit, 2)
        if float(load) > limit:
            result["reasons"].append("load_high")
    except (KeyError, TypeError, ValueError):
        result["reasons"].append("load_unknown")
    # Gate on the hotter of CPU and GPU: under ollama/Metal inference the
    # GPU runs hotter than the CPU, so a cool CPU sensor can otherwise admit
    # a pack that reheats the whole SoC (55C limit).
    cpu_temp = _as_temp(body.get("cpu_temp_c"))
    gpu_temp = _as_temp(body.get("gpu_temp_c"))
    if (cpu_temp is None or gpu_temp is None) and ssh_fallback \
            and not result["reasons"]:
        # heartbeat may lack either field (root-owned adanest script) —
        # same read-only fallback pattern as the load probe.
        host = os.environ.get("KK_MAC_SSH_HOST", "kk-mac")
        for flag, slot in (("-c", "cpu"), ("-g", "gpu")):
            out = _run_text(
                ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                 host, "~/.local/bin/smctemp " + flag],
                timeout=12)
            if not out:
                continue
            parsed = _as_temp(out.strip().splitlines()[0])
            if slot == "cpu" and cpu_temp is None:
                cpu_temp = parsed
            elif slot == "gpu" and gpu_temp is None:
                gpu_temp = parsed
    temps = [t for t in (cpu_temp, gpu_temp) if t is not None]
    result["cpu_temp_c"] = max(temps) if temps else None
    result["gpu_temp_c"] = gpu_temp
    path = state_path or TEMP_STATE_PATH
    result["temp_cooling"] = _cooling_active(path)
    resume, cooldown, bad_config = _thermal_config(
        max_temp_c, resume_temp_c, min_cooldown_s)
    result["thermal_config_valid"] = not bad_config
    if not result["thermal_opt_out"]:
        if bad_config:
            result["reasons"].append("thermal_config_invalid")
        reason = _thermal_reason(
            result["cpu_temp_c"], max_temp_c, resume, path,
            now=now, min_cooldown_s=cooldown,
            allow_unknown_temp=_flag(allow_unknown_temp,
                                     ALLOW_UNKNOWN_TEMP))
        # A temp_unknown is only the deciding reason: when another gate
        # already denies, don't add noise (and don't let a skipped probe
        # rewrite the reason vocabulary callers assert on).
        if reason and (reason != "temp_unknown" or not result["reasons"]):
            result["reasons"].append(reason)
        result["temp_cooling"] = _cooling_active(path)
    # Overload gate: KK-Mac is an owner-first box — a busy node defers
    # the opportunistic lane. Signals, best available first: tmux_jobs
    # non-empty (work is running on the node), an explicit load_ok flag,
    # or load1/cpu_cores above max_load_pc — absent fields are skipped.
    busy = []
    if require_idle:
        tmux = body.get("tmux_jobs")
        if isinstance(tmux, str) and tmux.strip():
            busy.append("tmux_jobs")
        elif isinstance(tmux, list) and tmux:
            busy.append("tmux_jobs")
    if body.get("load_ok") is False:
        busy.append("load_ok")
    try:
        load1 = float(body.get("load1"))
        cores = float(body.get("cpu_cores") or 0)
        if cores > 0 and load1 / cores > max_load_pc:
            busy.append("load1")
    except (TypeError, ValueError):
        pass
    result["node_busy"] = bool(busy)
    if busy:
        result["reasons"].append("node_busy:" + "+".join(busy))
    result["eligible"] = not result["reasons"]
    return result


LOCAL_HOSTS = frozenset({"local", "localhost", "127.0.0.1", "::1"})

# KK-Mac local time is ICT (+7) — the same fixed offset kanban-dispatch
# uses for its quiet-hours windows.
QUIET_TZ_OFFSET_H = 7


def quiet_hours_active(win: str, *, now: float | None = None,
                       tz_offset_h: int = QUIET_TZ_OFFSET_H
                       ) -> bool | None:
    """True when `now` falls inside the do-not-run window
    "HH:MM-HH:MM" (kk-mac local time; wraps midnight), False outside,
    None when the configured window is malformed — callers decide, and
    the lane worker treats a malformed configured window as a deny
    (fail closed, same posture as every other gate in this lane)."""
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*$",
                 win or "")
    if not m:
        return None
    lo = int(m.group(1)) * 60 + int(m.group(2))
    hi = int(m.group(3)) * 60 + int(m.group(4))
    if not (0 <= lo < 1440 and 0 <= hi < 1440) or lo == hi:
        return None
    t = time.time() if now is None else now
    local = datetime.fromtimestamp(
        t, tz=timezone(timedelta(hours=tz_offset_h)))
    cur = local.hour * 60 + local.minute
    return lo <= cur < hi if lo < hi else (cur >= lo or cur < hi)


def _which(*names: str) -> str | None:
    for name in names:
        for d in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin",
                  "/usr/sbin", "/sbin",
                  os.path.expanduser("~/.local/bin")):
            p = os.path.join(d, name)
            if os.path.isfile(p) and os.access(p, os.X_OK):
                return p
    return None


def _run_text(cmd: list[str], timeout: int = 10) -> str | None:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _as_temp(value) -> float | None:
    """Coerce a sensor reading to a plausible celsius value."""
    try:
        t = float(value)
    except (TypeError, ValueError):
        return None
    return t if 0 < t < 150 else None


# In-process fallback for an unwritable cache: a thermal deny MUST survive
# to the next call in this process. Cross-process/host holds still share the
# file (see the per-host limitation note in the module docstring).
_MEM_THERMAL_STATE: dict[str, dict] = {}


def _thermal_state(state_path: str) -> dict:
    disk: dict = {}
    try:
        with open(state_path) as f:
            value = json.load(f)
        if isinstance(value, dict):
            disk = value
    except (OSError, ValueError, TypeError):
        pass
    # An in-process hold wins over an on-disk "clear" — fail closed when
    # the cache path cannot be written.
    mem = _MEM_THERMAL_STATE.get(state_path) or {}
    return dict(mem) if mem.get("cooling") is True else disk


def _cooling_active(state_path: str) -> bool:
    return _thermal_state(state_path).get("cooling") is True


def _set_cooling(state_path: str, cooling: bool, *, now: float | None = None,
                 denied_at: float | None = None) -> bool:
    """Atomically persist the sticky thermal hold; `denied_at` anchors the
    minimum cool-down. The in-process copy is updated FIRST so a failed
    disk write can never quietly open the gate. Returns True only when the
    state was durably written — a failed CLEAR keeps the hold in force."""
    state = _thermal_state(state_path)
    ts = time.time() if now is None else now
    state["cooling"] = bool(cooling)
    state["ts"] = ts
    if cooling:
        state["denied_at"] = ts if denied_at is None else denied_at
    else:
        state.pop("denied_at", None)
    _MEM_THERMAL_STATE[state_path] = dict(state)
    try:
        parent = os.path.dirname(state_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = state_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(state, f)
        os.replace(tmp, state_path)
        return True
    except (OSError, ValueError, TypeError):
        return False


def _thermal_reason(temp: float | None, max_temp_c: float,
                    resume_temp_c: float, state_path: str, *,
                    now: float | None = None,
                    min_cooldown_s: float = 0.0,
                    allow_unknown_temp: bool = False) -> str | None:
    """Deny while hot, keep denying until visibly cool AND the minimum
    cool-down has elapsed, and deny unknown temperature off-host unless the
    operator explicitly opted out. Reasons stay in the existing vocabulary
    (`temp_high`, `temp_cooldown`, plus `temp_unknown`)."""
    current = time.time() if now is None else now
    state = _thermal_state(state_path)
    cooling = state.get("cooling") is True
    if temp is not None and temp > max_temp_c:
        _set_cooling(state_path, True, now=current, denied_at=current)
        return "temp_high"
    if cooling:
        denied = state.get("denied_at")
        try:
            elapsed = (current - float(denied)
                       if denied is not None else float(min_cooldown_s))
        except (TypeError, ValueError):
            elapsed = float(min_cooldown_s)
        if temp is not None and temp <= resume_temp_c \
                and elapsed >= min_cooldown_s \
                and _set_cooling(state_path, False, now=current):
            return None
        # Still hot, still inside the cool-down, OR the cache cannot be
        # updated: hold the lane closed either way.
        return "temp_cooldown"
    if temp is None and not allow_unknown_temp:
        return "temp_unknown"
    return None


def thermal_gate(*, snap: dict | None = None, **kwargs) -> dict:
    """Thermal-only projection of snapshot() — the runner's claim path uses
    this so temperature thresholds and hysteresis state live in ONE place.
    Pass `snap` to reuse an ALREADY-TAKEN admission snapshot (one MDDB
    search, no state-transition race); with no snap this takes one itself.
    Non-thermal reasons (load/disk/owner) are deliberately filtered out: the
    caller keeps its own claim gates and fallback semantics."""
    snap = snapshot(**kwargs) if snap is None else snap
    reasons = [r for r in (snap.get("reasons") or [])
               if r in THERMAL_REASONS]
    return {"eligible": not reasons, "reasons": reasons,
            "cpu_temp_c": snap.get("cpu_temp_c"),
            "gpu_temp_c": snap.get("gpu_temp_c"),
            "temp_cooling": bool(snap.get("temp_cooling")),
            "thermal_opt_out": bool(snap.get("thermal_opt_out")),
            "thermal_config_valid": bool(
                snap.get("thermal_config_valid", True))}


def _local_load_1m() -> float | None:
    if os.uname().sysname == "Darwin":
        sysctl = _which("sysctl") or "/usr/sbin/sysctl"
        out = _run_text([sysctl, "-n", "vm.loadavg"])
        if out:
            m = re.search(r"\d+(?:\.\d+)?", out)
            return float(m.group(0)) if m else None
        return None
    try:
        return float(open("/proc/loadavg").read().split()[0])
    except (OSError, ValueError, IndexError):
        return None


def _local_tmux_jobs() -> str:
    tmux = _which("tmux")
    if not tmux:
        return ""
    out = _run_text([tmux, "ls"])
    if not out:
        return ""
    return ",".join(
        line.split(":", 1)[0] for line in out.splitlines() if line.strip())


def _local_temp_c() -> float | None:
    smctemp = _which("smctemp")
    if not smctemp:
        return None
    out = _run_text([smctemp, "-c"])
    return _as_temp(out.strip().splitlines()[0]) if out else None


def _local_gpu_temp_c() -> float | None:
    """GPU temperature — hotter than CPU under ollama/Metal inference."""
    smctemp = _which("smctemp")
    if not smctemp:
        return None
    out = _run_text([smctemp, "-g"])
    return _as_temp(out.strip().splitlines()[0]) if out else None


def local_snapshot(
    *,
    host: str = "local",
    min_disk_gb: int = 20,
    # Fallback only: used when os.cpu_count() is unavailable.
    max_load_1m: float = 4.0,
    max_load_per_core: float = 1.0,
    max_temp_c: float = 55.0,
    resume_temp_c: float = TEMP_RESUME_C,
    min_cooldown_s: float = THERMAL_COOLDOWN_S,
    state_path: str | None = None,
    thermal_opt_out: bool | None = None,
    allow_unknown_temp: bool | None = None,
    require_idle: bool = True,
    max_load_pc: float = 1.0,
    ollama_url: str = "http://127.0.0.1:11434",
    now: float | None = None,
) -> dict:
    """On-host self-gate for the dedicated lane worker — the same
    thresholds as snapshot() but sourced from local ground truth instead
    of the MDDB heartbeat, so a worker sitting on the node itself gates
    on what is true right now, not on a heartbeat up to 15 min old.
    Read-only probes only: ollama /api/version, loadavg, statvfs,
    smctemp -c/-g, tmux ls."""
    result = {
        "host": host,
        "eligible": False,
        "lane": "kk_mac_local",
        "source": "local_self",
        "reasons": [],
        "heartbeat_age_s": 0.0,
        "ollama_ok": None,
        "disk_free_gb": None,
        "load_1m": None,
        "cpu_cores": None,
        "load_limit": None,
        "cpu_temp_c": None,
        "gpu_temp_c": None,
        "node_busy": None,
        "temp_cooling": False,
        "thermal_opt_out": _flag(thermal_opt_out, THERMAL_OPT_OUT),
        "thermal_config_valid": True,
    }
    try:
        req = urllib.request.Request(
            ollama_url.rstrip("/") + "/api/version")
        with urllib.request.urlopen(req, timeout=5) as r:
            result["ollama_ok"] = r.status == 200
    except Exception:
        result["ollama_ok"] = False
    if result["ollama_ok"] is not True:
        result["reasons"].append("ollama_unhealthy")
    try:
        st = os.statvfs("/")
        result["disk_free_gb"] = round(st.f_bavail * st.f_frsize / 1e9, 1)
        if result["disk_free_gb"] < min_disk_gb:
            result["reasons"].append("disk_low")
    except OSError:
        result["reasons"].append("disk_unknown")
    load = _local_load_1m()
    result["load_1m"] = load
    cores = os.cpu_count() or 0
    limit, cores = load_gate_limit(
        max_load_1m=max_load_1m,
        max_load_per_core=max_load_per_core,
        cpu_cores=cores,
    )
    result["cpu_cores"] = cores or None
    result["load_limit"] = round(limit, 2)
    if load is None:
        result["reasons"].append("load_unknown")
    elif load > limit:
        result["reasons"].append("load_high")
    cpu_temp = _local_temp_c()
    gpu_temp = _local_gpu_temp_c()
    temps = [t for t in (cpu_temp, gpu_temp) if t is not None]
    # cpu_temp_c stays the gate field for existing consumers but carries
    # the hotter sensor — the GPU is what heats under local inference.
    result["cpu_temp_c"] = max(temps) if temps else None
    result["gpu_temp_c"] = gpu_temp
    path = state_path or TEMP_STATE_PATH
    result["temp_cooling"] = _cooling_active(path)
    resume, cooldown, bad_config = _thermal_config(
        max_temp_c, resume_temp_c, min_cooldown_s)
    result["thermal_config_valid"] = not bad_config
    if not result["thermal_opt_out"]:
        if bad_config:
            result["reasons"].append("thermal_config_invalid")
        reason = _thermal_reason(
            result["cpu_temp_c"], max_temp_c, resume, path,
            now=now if now is not None else time.time(),
            min_cooldown_s=cooldown,
            allow_unknown_temp=_flag(allow_unknown_temp,
                                     ALLOW_UNKNOWN_TEMP))
        if reason:
            result["reasons"].append(reason)
        result["temp_cooling"] = _cooling_active(path)
    busy = []
    if require_idle:
        tmux = _local_tmux_jobs()
        result["tmux_jobs"] = tmux
        if tmux:
            busy.append("tmux_jobs")
    if cores > 0 and load is not None and load / cores > max_load_pc:
        busy.append("load1")
    result["node_busy"] = bool(busy)
    if busy:
        result["reasons"].append("node_busy:" + "+".join(busy))
    result["eligible"] = not result["reasons"]
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="KKs-Mac-Studio")
    parser.add_argument("--local", action="store_true",
                        help="on-host self-gate (run on the node itself) "
                             "instead of the MDDB heartbeat snapshot")
    parser.add_argument("--url", default="http://100.102.134.91:11026/v1")
    parser.add_argument("--max-age-s", type=int, default=900)
    parser.add_argument("--min-disk-gb", type=int, default=20)
    parser.add_argument("--allow-busy", action="store_true",
                        help="admit even when the node reports work")
    parser.add_argument("--max-load-pc", type=float, default=1.0)
    parser.add_argument("--max-load-per-core", type=float, default=1.0,
                        help="load ceiling per reported CPU core "
                             "(default 1.0; absolute 4.0 only when core "
                             "count is unknown)")
    parser.add_argument("--resume-temp-c", type=float,
                        default=TEMP_RESUME_C,
                        help="re-admit temperature after a thermal deny")
    parser.add_argument("--cooldown-s", type=float,
                        default=THERMAL_COOLDOWN_S,
                        help="minimum seconds after a thermal deny")
    parser.add_argument("--allow-unknown-temp", action="store_true",
                        help="do not fail closed on an unknown temperature")
    parser.add_argument("--thermal-opt-out", action="store_true",
                        help="disable ALL thermal gating (operator escape)")
    args = parser.parse_args()
    thermal_kw = {
        "resume_temp_c": args.resume_temp_c,
        "min_cooldown_s": args.cooldown_s,
        # None = keep the env opt-out (never silently override it with a
        # CLI default of False); True = explicit flag on this invocation.
        "allow_unknown_temp": True if args.allow_unknown_temp else None,
        "thermal_opt_out": True if args.thermal_opt_out else None,
    }
    if args.local:
        result = local_snapshot(min_disk_gb=args.min_disk_gb,
                                require_idle=not args.allow_busy,
                                max_load_pc=args.max_load_pc,
                                max_load_per_core=args.max_load_per_core,
                                **thermal_kw)
        print(json.dumps(result, sort_keys=True))
        return 0 if result["eligible"] else 2
    try:
        result = snapshot(
            host=args.host,
            url=args.url,
            max_age_s=args.max_age_s,
            min_disk_gb=args.min_disk_gb,
            require_idle=not args.allow_busy,
            max_load_pc=args.max_load_pc,
            max_load_per_core=args.max_load_per_core,
            **thermal_kw,
        )
    except Exception as exc:
        result = {
            "host": args.host,
            "eligible": False,
            "lane": "kk_mac_local",
            "reasons": [f"heartbeat_probe_failed:{type(exc).__name__}"],
        }
    print(json.dumps(result, sort_keys=True))
    return 0 if result["eligible"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
