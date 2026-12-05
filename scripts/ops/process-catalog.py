#!/usr/bin/env python3
"""process-catalog.py — read-only per-host process census.

Emits one JSON document on stdout:

  {host, platform, at, sample_s, proc_count,
   procs: [{pid, ppid, unit, user, uid, etimes, etime, cpu_pct,
            mem_pct, rss_mb, cgroup, comm, cmdline_hash,
            args_redacted}],
   listeners: [{proto, port, bind, proc_comm, pid}],
   anomalies: [{class, ...}]}

Anomaly classes (host-local rules only — UNDECLARED-LISTENER is added
controller-side by process-catalog-report.py, which owns the declared-
port set extracted from the repo SSOT):

  ORPHAN            user-owned (uid != 0), PPID=1, and the cgroup has no
                    app-level .service/.scope leaf — not attributable to
                    a systemd unit (manual ps audit 2026-12-05 found
                    `opencode serve --service` exactly like this).
  NO-UNIT           cgroup sits under user@<uid>.service/app.slice but
                    the leaf is not a .service/.scope — nohup/setsid
                    leftovers that never got a unit.
  LONG-RUNNING      user process older than --long-running-days (30d).
  RESOURCE-OUTLIER  cpu_pct > --cpu-outlier or rss_mb > --rss-outlier-mb
                    (feeds OPS-1726 governance stats).

SECURITY: cmdline may carry tokens. Reports store comm +
sha256(cmdline) + args_redacted (sensitive flag values and token-like
strings masked). Raw argv is never emitted.

Linux reads /proc directly (stat/status/cmdline/cgroup) plus one `ss`
snapshot; cpu_pct is a real interval measurement over --sample-s, not
the lifetime average ps reports. macOS falls back to `ps`/`lsof` with
unit/cgroup fields null. stdlib only; well under the playbook budget.

Usage:
  process-catalog.py [--sample-s 0.4] [--long-running-days 30]
                     [--cpu-outlier 50] [--rss-outlier-mb 4096]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pwd
import re
import socket
import subprocess
import sys
import time
from datetime import datetime

# --- redaction ---------------------------------------------------------------

# Flags/env names whose values are secrets. `--flag=value`, `--flag value`,
# `-x value`, `NAME=value` forms are all covered.
SENSITIVE_NAME = re.compile(
    r"(?i)(api[_-]?key|apikey|token|secret|passw(or)?d|passwd|credential|"
    r"auth|bearer|private[_-]?key|access[_-]?key|session[_-]?key|"
    r"client[_-]?secret)")
# `--foo=bar`, `-f=bar`, `NAME=bar`
KV_RE = re.compile(r"^(-{1,2}[\w.-]+|[A-Za-z_][A-Za-z0-9_]*)=(.*)$")
# A standalone long opaque string is probably a token even without a flag.
TOKENISH_RE = re.compile(r"^[A-Za-z0-9_\-+/=.]{24,}$")
ARGS_REDACT_CAP = 500


def redact_arg(arg: str, prev_sensitive: bool) -> tuple[str, bool]:
    """Return (possibly-redacted arg, whether THIS arg name is sensitive)."""
    m = KV_RE.match(arg)
    name, value = (m.group(1), m.group(2)) if m else (arg, None)
    sensitive = bool(SENSITIVE_NAME.search(name)) or prev_sensitive
    if value is not None:
        if SENSITIVE_NAME.search(name) or TOKENISH_RE.match(value):
            return f"{name}=«redacted»", sensitive
        return arg, sensitive
    if sensitive and arg and not arg.startswith("-"):
        return "«redacted»", sensitive
    if TOKENISH_RE.match(arg) and not arg.startswith("-"):
        return "«redacted»", False
    return arg, bool(SENSITIVE_NAME.search(arg))


def redact_cmdline(cmdline: bytes) -> str:
    args = [a.decode("utf-8", "replace") for a in cmdline.split(b"\0") if a]
    out, prev_sens = [], False
    for a in args:
        r, prev_sens = redact_arg(a, prev_sens)
        out.append(r)
    s = " ".join(out)
    return s[:ARGS_REDACT_CAP] + ("…" if len(s) > ARGS_REDACT_CAP else "")


# --- /proc helpers ------------------------------------------------------------

def read_cmdline(pid: int) -> bytes:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read()
    except OSError:
        return b""


def read_cgroup(pid: int) -> str | None:
    try:
        with open(f"/proc/{pid}/cgroup") as f:
            for line in f:
                if line.startswith("0::"):
                    return line[3:].strip() or None
    except OSError:
        pass
    return None


def proc_stat_fields(pid: int) -> dict | None:
    """pid,ppid,uid,starttime_jiffies,utime,stime,rss_pages from /proc."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            raw = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    # comm is field 2, may contain spaces/parens — split after last ')'.
    try:
        rp = raw.rindex(")")
        rest = raw[rp + 2:].split()
        # rest[0]=state(3) ... fields 3..52 map to rest[0..49]
        ppid = int(rest[1])          # field 4
        utime = int(rest[11])        # field 14
        stime = int(rest[12])        # field 15
        starttime = int(rest[19])    # field 22
        rss_pages = int(rest[21])    # field 24
    except (ValueError, IndexError):
        return None
    try:
        st = os.stat(f"/proc/{pid}")
        uid = st.st_uid
    except OSError:
        return None
    comm = raw[raw.index("(") + 1:rp]
    return {"pid": pid, "ppid": ppid, "uid": uid, "comm": comm,
            "utime": utime, "stime": stime, "starttime": starttime,
            "rss_pages": rss_pages}


def proc_rss_mb(pid: int) -> float | None:
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024.0, 1)
    except OSError:
        pass
    return None


def mem_total_mb() -> float | None:
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 1024.0, 1)
    except OSError:
        pass
    return None


def uptime_seconds() -> float:
    try:
        with open("/proc/uptime") as f:
            return float(f.read().split()[0])
    except OSError:
        return 0.0


def clk_tck() -> int:
    return os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100


# --- cgroup -> unit -----------------------------------------------------------

UNIT_SUFFIX_RE = re.compile(r"\.(service|scope|slice|mount|automount|swap|path|timer|socket|target)$")
USER_MGR_RE = re.compile(r"^user@\d+\.service$")


def unit_from_cgroup(cgroup: str | None) -> str | None:
    """Best-effort systemd unit name from a cgroup v2 path.

    Returns the leaf unit-ish component: the last path element when it
    carries a unit suffix (.service/.scope/.slice/...), else the last
    element regardless (app.slice leaf shows up as 'app.slice')."""
    if not cgroup:
        return None
    parts = [p for p in cgroup.split("/") if p]
    if not parts:
        return None
    # Skip container-runtime wrappers (docker-<id>.scope, libpod-*,
    # containerd) — still return the leaf; consumers see .scope.
    leaf = parts[-1]
    if UNIT_SUFFIX_RE.search(leaf):
        return unescape_unit(leaf)
    # Path ends at a slice (e.g. .../app.slice) — that IS the leaf unit-ish.
    return unescape_unit(leaf)


def unescape_unit(s: str) -> str:
    """Undo systemd cgroup escaping (\\x2d -> '-', etc.)."""
    return re.sub(r"\\x([0-9a-fA-F]{2})",
                  lambda m: chr(int(m.group(1), 16)), s)


def under_app_slice_unmanaged(cgroup: str | None) -> bool:
    """True when the cgroup is user@<uid>.service/.../app.slice/... and NO
    component below app.slice carries a .service/.scope suffix — the
    nohup/setsid leftover signature (manual spawn never got a unit)."""
    if not cgroup:
        return False
    parts = [unescape_unit(p) for p in cgroup.split("/") if p]
    if not any(USER_MGR_RE.match(p) for p in parts):
        return False
    if "app.slice" not in parts:
        return False
    i = parts.index("app.slice")
    rest = parts[i + 1:]
    if not rest:
        return True
    return not any(re.search(r"\.(service|scope)$", p) for p in rest)


INFRA_SCOPE_RE = re.compile(r"^(init|session-\d+)\.scope$")


def managed_units(cgroup: str | None) -> list[str]:
    """All .service/.scope cgroup components that count as real unit
    attribution — excludes the user manager (user@<uid>.service) and
    logind/init infra scopes. Scans EVERY component, not just the leaf,
    because container/runtime sub-cgroups (…/foo.service/libpod-…)
    have no unit suffix themselves."""
    if not cgroup:
        return []
    out = []
    for p in cgroup.split("/"):
        p = unescape_unit(p)
        if re.search(r"\.(service|scope)$", p) \
                and not USER_MGR_RE.match(p) \
                and not INFRA_SCOPE_RE.match(p):
            out.append(p)
    return out


# --- listeners ---------------------------------------------------------------

def parse_ss_listeners() -> list[dict]:
    """ss -H -tlnp / -ulnp -> [{proto,port,bind,proc_comm,pid}]."""
    out: list[dict] = []
    for proto, flag in (("tcp", "-tlnp"), ("udp", "-ulnp")):
        try:
            p = subprocess.run(
                ["ss", "-H", flag], capture_output=True, text=True,
                timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if p.returncode != 0:
            continue
        for line in p.stdout.splitlines():
            fields = line.split()
            if len(fields) < 4:
                continue
            local = fields[3]
            # local = "[::1]:8080" or "0.0.0.0:22" or "*:53" or
            # "[fe80::1]%eth0:546" — split at the LAST colon.
            if ":" not in local:
                continue
            bind_addr, _, port_s = local.rpartition(":")
            # ss prints scoped v6 as "[fe80::1%eth0]:port" or
            # "[fe80::1]%eth0:port" — brackets/zone are not the bind addr.
            bind_addr = bind_addr.replace("[", "").replace("]", "")
            if "%" in bind_addr:
                bind_addr = bind_addr.split("%", 1)[0]
            try:
                port = int(port_s)
            except ValueError:
                continue
            proc_comm = pid = None
            pm = re.search(r'users:\(\("([^"]+)",pid=(\d+)', line)
            if pm:
                proc_comm, pid = pm.group(1), int(pm.group(2))
            out.append({"proto": proto, "port": port,
                        "bind": bind_addr, "proc_comm": proc_comm,
                        "pid": pid})
    # dedupe (a socket can appear once per proto only, but be safe)
    seen, dedup = set(), []
    for l in out:
        k = (l["proto"], l["port"], l["bind"], l["pid"])
        if k not in seen:
            seen.add(k)
            dedup.append(l)
    return dedup


# --- etime formatting ---------------------------------------------------------

def fmt_etime(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, sec = divmod(s, 60)
    if d:
        return f"{d}-{h:02d}:{m:02d}:{sec:02d}"
    return f"{h:02d}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


# --- Linux census -------------------------------------------------------------

def census_linux(sample_s: float, long_days: float,
                 cpu_out: float, rss_out_mb: float) -> dict:
    t0 = time.monotonic()
    clk = clk_tck()
    uptime = uptime_seconds()
    total_mb = mem_total_mb()

    # snapshot 1 of cpu counters
    snap1 = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        st = proc_stat_fields(pid)
        if st:
            snap1[pid] = st
    time.sleep(sample_s)
    wall = max(time.monotonic() - t0 - 0.05, 0.05)  # approx wall for delta
    snap2 = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        st = proc_stat_fields(pid)
        if st:
            snap2[pid] = st

    procs = []
    anomalies = []
    for pid, st in snap2.items():
        prev = snap1.get(pid)
        cpu_pct = None
        if prev:
            dj = (st["utime"] + st["stime"]) - (prev["utime"] + prev["stime"])
            # jiffies -> cpu-seconds -> % of one CPU (ps convention, may >100)
            cpu_pct = round(dj / clk / wall * 100.0, 1)
        etimes = None
        if st["starttime"]:
            etimes = max(0.0, uptime - st["starttime"] / clk)
        rss_mb = proc_rss_mb(pid)
        cgroup = read_cgroup(pid)
        cmdline = read_cmdline(pid)
        cmd_hash = (hashlib.sha256(cmdline).hexdigest()
                    if cmdline else None)
        args_red = redact_cmdline(cmdline) if cmdline else ""
        unit = unit_from_cgroup(cgroup)
        try:
            user = pwd.getpwuid(st["uid"]).pw_name
        except KeyError:
            user = str(st["uid"])
        mem_pct = (round(rss_mb / total_mb * 100.0, 2)
                   if rss_mb is not None and total_mb else None)
        procs.append({
            "pid": pid, "ppid": st["ppid"], "unit": unit, "user": user,
            "uid": st["uid"], "etimes": round(etimes, 1) if etimes is not None else None,
            "etime": fmt_etime(etimes), "cpu_pct": cpu_pct,
            "mem_pct": mem_pct, "rss_mb": rss_mb, "cgroup": cgroup,
            "comm": st["comm"], "cmdline_hash": cmd_hash,
            "args_redacted": args_red,
        })

    # --- anomaly rules -------------------------------------------------------
    sess_long: dict[str, list] = {}
    for pr in procs:
        uid, ppid = pr["uid"], pr["ppid"]
        cg = pr["cgroup"] or ""
        unit = pr["unit"]
        units = managed_units(cg)

        # ORPHAN: user-owned, reparented to init, no attributable unit —
        # i.e. no managed .service/.scope anywhere in its cgroup.
        # The user manager itself (systemd --user, PPID=1 by design,
        # cgroup user@<uid>.service/init.scope) is infrastructure.
        is_user_manager = (
            pr["comm"] == "systemd"
            and re.search(r"/user@\d+\.service/init\.scope$", cg) is not None)
        if uid != 0 and ppid == 1 and not units and not is_user_manager:
            anomalies.append({
                "class": "ORPHAN", "pid": pr["pid"], "comm": pr["comm"],
                "user": pr["user"], "etime": pr["etime"],
                "unit": unit, "cgroup": cg,
                "detail": "PPID=1 user process with no app-level "
                          "service/scope cgroup",
            })

        # NO-UNIT: under user@<uid>.service/app.slice with no
        # .service/.scope leaf anywhere below app.slice — manual
        # nohup/setsid leftovers.
        if under_app_slice_unmanaged(cg):
            anomalies.append({
                "class": "NO-UNIT", "pid": pr["pid"],
                "comm": pr["comm"], "user": pr["user"],
                "etime": pr["etime"], "unit": unit, "cgroup": cg,
                "detail": "process under app.slice without a "
                          ".service/.scope leaf",
            })

        # LONG-RUNNING: user process older than the threshold that is NOT
        # attributable to a managed unit — a 45-day dbus.service is normal,
        # a 45-day nohup'd script is a stale-session candidate. init.scope
        # residents (user managers, sd-pam) are infrastructure; session
        # scopes collapse to one anomaly per scope below.
        sess = re.search(r"(session-\d+)\.scope", cg)
        in_init_scope = "init.scope" in cg
        if uid != 0 and pr["etimes"] is not None \
                and pr["etimes"] > long_days * 86400 \
                and not units and not in_init_scope:
            if sess:
                sess_long.setdefault(sess.group(1), []).append(pr)
            else:
                anomalies.append({
                    "class": "LONG-RUNNING", "pid": pr["pid"],
                    "comm": pr["comm"], "user": pr["user"],
                    "etime": pr["etime"], "etimes": pr["etimes"],
                    "unit": unit,
                    "detail": f"unmanaged user process older than "
                              f"{long_days:g}d",
                })

        # RESOURCE-OUTLIER
        if (pr["cpu_pct"] is not None and pr["cpu_pct"] > cpu_out) or \
                (pr["rss_mb"] is not None and pr["rss_mb"] > rss_out_mb):
            anomalies.append({
                "class": "RESOURCE-OUTLIER", "pid": pr["pid"],
                "comm": pr["comm"], "user": pr["user"],
                "etime": pr["etime"], "unit": unit,
                "cpu_pct": pr["cpu_pct"], "rss_mb": pr["rss_mb"],
                "detail": f"cpu_pct>{cpu_out:g} or rss_mb>{rss_out_mb:g}",
            })

    for scope, members in sess_long.items():
        oldest = max(members, key=lambda m: m["etimes"] or 0)
        anomalies.append({
            "class": "LONG-RUNNING", "pid": oldest["pid"],
            "comm": f"{scope} ({len(members)} procs)",
            "user": oldest["user"], "etime": oldest["etime"],
            "etimes": oldest["etimes"], "unit": scope,
            "detail": f"login session scope older than {long_days:g}d "
                      f"({len(members)} processes)",
        })

    listeners = parse_ss_listeners()
    return {
        "host": socket.gethostname().split(".")[0],
        "platform": "linux",
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "sample_s": sample_s,
        "proc_count": len(procs),
        "mem_total_mb": total_mb,
        "procs": procs,
        "listeners": listeners,
        "anomalies": anomalies,
    }


# --- macOS fallback -----------------------------------------------------------

def census_darwin(sample_s: float, long_days: float,
                  cpu_out: float, rss_out_mb: float) -> dict:
    """ps/lsof fallback — no cgroup/unit data on macOS."""
    t0 = time.monotonic()
    try:
        p = subprocess.run(
            ["ps", "-axo", "pid=,ppid=,user=,etimes=,%cpu=,%mem=,rss=,"
             "comm=,args="],
            capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"host": socket.gethostname().split(".")[0],
                "platform": "darwin", "error": f"ps: {e}"}
    procs, anomalies = [], []
    for line in p.stdout.splitlines():
        parts = line.strip().split(None, 8)
        if len(parts) < 9:
            continue
        try:
            pid, ppid = int(parts[0]), int(parts[1])
            etimes = float(parts[3])
            cpu_pct, mem_pct = float(parts[4]), float(parts[5])
            rss_mb = round(int(parts[6]) / 1024.0, 1)
        except ValueError:
            continue
        user, comm = parts[2], parts[7]
        args = parts[8] if len(parts) > 8 else ""
        uid = 0 if user == "root" else -1  # unknown -> treat as user-owned
        raw = (comm + " " + args).encode()
        etimes_v = etimes
        pr = {
            "pid": pid, "ppid": ppid, "unit": None, "user": user,
            "uid": uid, "etimes": round(etimes_v, 1),
            "etime": fmt_etime(etimes_v), "cpu_pct": round(cpu_pct, 1),
            "mem_pct": mem_pct, "rss_mb": rss_mb, "cgroup": None,
            "comm": comm,
            "cmdline_hash": hashlib.sha256(raw).hexdigest() if raw else None,
            "args_redacted": redact_cmdline(raw),
        }
        procs.append(pr)
        if uid != 0 and ppid == 1:
            anomalies.append({"class": "ORPHAN", "pid": pid,
                              "comm": comm, "user": user,
                              "etime": pr["etime"], "unit": None,
                              "detail": "PPID=1 (no cgroup data on "
                                        "darwin)"})
        if uid != 0 and etimes_v > long_days * 86400:
            anomalies.append({"class": "LONG-RUNNING", "pid": pid,
                              "comm": comm, "user": user,
                              "etime": pr["etime"], "etimes": etimes_v,
                              "detail": f"user process older than "
                                        f"{long_days:g}d"})
        if cpu_pct > cpu_out or rss_mb > rss_out_mb:
            anomalies.append({"class": "RESOURCE-OUTLIER", "pid": pid,
                              "comm": comm, "user": user,
                              "etime": pr["etime"], "cpu_pct": cpu_pct,
                              "rss_mb": rss_mb,
                              "detail": "cpu/rss over outlier threshold"})
    listeners = []
    try:
        p = subprocess.run(
            ["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-iUDP"],
            capture_output=True, text=True, timeout=15)
        for line in p.stdout.splitlines()[1:]:
            parts = line.split()
            if len(parts) < 9:
                continue
            name = parts[8]
            m = re.match(r"^(.*):(\d+)$", name)
            if not m:
                continue
            listeners.append({"proto": "tcp" if "TCP" in parts[7] else "udp",
                              "port": int(m.group(2)),
                              "bind": m.group(1),
                              "proc_comm": parts[0], "pid": int(parts[1])})
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return {
        "host": socket.gethostname().split(".")[0],
        "platform": "darwin",
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "sample_s": sample_s,
        "note": "darwin fallback: ps/lsof only, no cgroup/unit data",
        "proc_count": len(procs),
        "procs": procs,
        "listeners": listeners,
        "anomalies": anomalies,
    }


# --- main ---------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sample-s", type=float, default=0.4,
                    help="cpu percent measurement window (linux /proc delta)")
    ap.add_argument("--long-running-days", type=float, default=30.0)
    ap.add_argument("--cpu-outlier", type=float, default=50.0)
    ap.add_argument("--rss-outlier-mb", type=float, default=4096.0)
    args = ap.parse_args()

    if sys.platform.startswith("linux"):
        doc = census_linux(args.sample_s, args.long_running_days,
                           args.cpu_outlier, args.rss_outlier_mb)
    elif sys.platform == "darwin":
        doc = census_darwin(args.sample_s, args.long_running_days,
                            args.cpu_outlier, args.rss_outlier_mb)
    else:
        doc = {"host": socket.gethostname().split(".")[0],
               "platform": sys.platform,
               "error": f"unsupported platform {sys.platform}"}
    json.dump(doc, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
