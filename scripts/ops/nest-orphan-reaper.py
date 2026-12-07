#!/usr/bin/env python3
"""nest-orphan-reaper — kill orphaned nest-worker pack runners.

Detects python processes executing tools out of ~/.cache/nest-worker/*/tools/
(e.g. classify.py slip-classify) that have been reparented away from their
pack wrapper — the takeout-nest-worker pack timeout kills the /bin/sh -c
wrapper but not the python grandchild (OPS-2077, found 2026-12-07 on idc03:
four orphans ran up to 27h, burned LiteLLM vision calls on a deleted
workdir, and pinned ~38G of scratch against nest-worker-gc's live-proc
gate).

Orphan signals (either is sufficient):
  - /proc/<pid>/cwd is deleted (the pack dir was cleaned up under it)
  - the parent process cmdline no longer references nest-worker/tools —
    i.e. the runner reparented to systemd --user (PPID 1 or the user
    manager) after its wrapper died

Action: SIGTERM first — pack tools install handlers that rmtree their
per-run scratch dir, which is also the disk-reclaim path. SIGKILL after
--grace seconds for survivors. --dry-run reports only.

Bridge mitigation: bounds orphan lifetime to the reaper cadence until
OPS-2077 lands the in-loop fix (killpg on timeout / pdeathsig watchdog /
discovery reaper). Once that ships, retire this job.

Usage: nest-orphan-reaper.py [--dry-run] [--grace 10]
"""
import argparse
import os
import signal
import sys
import time

PACK_TOOL_RE = "/.cache/nest-worker/"
PARENT_HINTS = ("nest-worker", "tools/")


def _cmdline(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except OSError:
        return ""


def _ppid(pid):
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            # stat field 4 = ppid; comm may contain spaces/parens so split
            # after the last ')' — fields after it are state,ppid,...
            tail = f.read().rsplit(b")", 1)[1].split()
            return int(tail[1])
    except (OSError, IndexError, ValueError):
        return 0


def _cwd_deleted(pid):
    try:
        return "(deleted)" in os.readlink(f"/proc/{pid}/cwd")
    except OSError:
        return False


def _etime(pid):
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            start_ticks = int(f.read().rsplit(b")", 1)[1].split()[19])
        hz = os.sysconf("SC_CLK_TCK")
        uptime = float(open("/proc/uptime").read().split()[0])
        secs = int(uptime - start_ticks / hz)
        d, rem = divmod(secs, 86400)
        h, rem = divmod(rem, 3600)
        m = rem // 60
        return f"{d}d{h}h{m}m" if d else (f"{h}h{m}m" if h else f"{m}m")
    except (OSError, IndexError, ValueError):
        return "?"


def find_orphans():
    me = os.getpid()
    out = []
    for name in os.listdir("/proc"):
        if not name.isdigit() or int(name) == me:
            continue
        cmd = _cmdline(int(name))
        if PACK_TOOL_RE not in cmd or "/tools/" not in cmd:
            continue
        pid = int(name)
        ppid = _ppid(pid)
        pcmd = _cmdline(ppid) if ppid > 1 else ""
        parent_alive = bool(pcmd) and any(h in pcmd for h in PARENT_HINTS)
        cwd_gone = _cwd_deleted(pid)
        if cwd_gone or not parent_alive:
            out.append((pid, ppid, _etime(pid), cmd[:120],
                        "cwd-deleted" if cwd_gone else "reparented"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--grace", type=int, default=10)
    args = ap.parse_args()

    orphans = find_orphans()
    if not orphans:
        print("nest-orphan-reaper: clean — no orphaned pack runners")
        return 0

    for pid, ppid, age, cmd, why in orphans:
        print(f"orphan pid={pid} ppid={ppid} age={age} via={why} cmd={cmd}")
        if args.dry_run:
            continue
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            continue
        deadline = time.time() + args.grace
        while time.time() < deadline:
            if not os.path.exists(f"/proc/{pid}"):
                break
            time.sleep(0.5)
        if os.path.exists(f"/proc/{pid}"):
            try:
                os.kill(pid, signal.SIGKILL)
                print(f"  pid={pid} SIGKILL after {args.grace}s grace")
            except ProcessLookupError:
                pass
    print(f"nest-orphan-reaper: {len(orphans)} orphan(s) {'found (dry-run)' if args.dry_run else 'signalled'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
