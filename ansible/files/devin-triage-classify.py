#!/usr/bin/env python3
"""devin-triage-classify.py — detect devin-desktop host stress on the local
host and name the remediation sub-line. READ-ONLY: probes processes, logs,
/tmp, memory and watchdog state; never mutates anything.

Printed contract: one sentinel line `TRIAGE_JSON:{...}` on stdout; ansible
parses it. Signature -> subline routing (first match wins):

  APP_DEAD_WATCHDOG_DEAD  0 procs AND (autorestart flag missing OR
                          watchdog timer inactive) -> watchdog-restore
  APP_DEAD                0 procs, watchdog armed -> none-watchdog-owns
                          (the watchdog owns relaunch; 30min cooldown)
  WATCHDOG_DEGRADED       app running but autorestart flag/timer dead
                          -> watchdog-restore
  EDQUOT                  /tmp write test fails or 'Disk quota exceeded'
                          FATAL in recent logs -> tmp-janitor-force
  MEM_PRESSURE            >=2 code-132 renderer-gone in <24h logs AND
                          (MemAvailable <4GiB OR swap used >75%)
                          -> worktree-reap (if clean+pushed /tmp worktrees)
                             else tmp-janitor-force (if /tmp >=50%)
                             else mem-relief-manual
  TMPFS_WORKTREE_PRESSURE clean+pushed /tmp git worktrees present
                          (>=1GiB total or >=3 count) -> worktree-reap
                          (dirty/unpushed ones are listed, never touched)
  TMP_PRESSURE            /tmp >=75% used -> tmp-janitor-force
  HEALTHY                 none of the above

2026-12-31 incident this encodes: dell /tmp tmpfs+usrquota hit EDQUOT ->
Chromium font_data_service FATAL -> renderer code-132 crash loop; five
clean+pushed dispatch worktrees held ~4.7G of tmpfs+swap. Reaping them +
janitor force-run is the sub-line; watchdog-restore covers the dead-flag
variant that left the app down 20min.
"""

import glob
import json
import os
import re
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
LOGS_DIR = os.path.join(HOME, ".config", "Devin", "logs")
AUTORESTART_FLAG = os.path.join(HOME, ".config", "devin", "watchdog-autorestart")
ARGV_JSON = os.path.join(HOME, ".devin", "argv.json")
DESKTOP_BIN = "/usr/share/devin-desktop/devin-desktop"


def sh(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                           timeout=timeout)
        return r.stdout.strip(), r.returncode
    except Exception:
        return "", 1


def read_meminfo():
    info = {}
    try:
        for line in open("/proc/meminfo"):
            k, _, v = line.partition(":")
            info[k.strip()] = int(v.strip().split()[0])  # kB
    except Exception:
        pass
    return info


def log_dirs_recent(hours=24):
    """Session log dirs modified within `hours`, newest first."""
    cutoff = time.time() - hours * 3600
    dirs = []
    for d in glob.glob(os.path.join(LOGS_DIR, "*")):
        try:
            if os.path.getmtime(d) >= cutoff:
                dirs.append(d)
        except OSError:
            pass
    return sorted(dirs, reverse=True)


def renderer_code_counts(dirs):
    """Count 'reason: X, code: N' renderer-gone events across log dirs."""
    counts = {}
    quota_fatal = 0
    for d in dirs:
        files = [os.path.join(d, "main.log")]
        files += glob.glob(os.path.join(d, "window*", "*.log"))
        for f in files:
            try:
                txt = open(f, errors="ignore").read()
            except OSError:
                continue
            for m in re.finditer(r"reason: [a-z_]+, code: (\d+)", txt):
                counts[m.group(1)] = counts.get(m.group(1), 0) + 1
            quota_fatal += txt.count("Disk quota exceeded")
    return counts, quota_fatal


def tmp_write_test():
    """8MiB write+fsync into /tmp — EDQUOT shows up here before the app does."""
    probe = "/tmp/.devin-triage-wtest"
    try:
        with open(probe, "wb") as f:
            f.write(b"\0" * (8 * 1024 * 1024))
            f.flush()
            os.fsync(f.fileno())
        os.unlink(probe)
        return True, ""
    except OSError as e:
        try:
            os.unlink(probe)
        except OSError:
            pass
        return False, str(e)


def tmp_usage():
    fstype, _ = sh("findmnt -n -o FSTYPE --target /tmp")
    pct_out, _ = sh("df --output=pcent /tmp | tail -1")
    m = re.search(r"(\d+)", pct_out)
    return fstype, int(m.group(1)) if m else -1


def watchdog_state():
    flag = os.path.exists(AUTORESTART_FLAG)
    uid = os.getuid()
    out, _ = sh(
        "XDG_RUNTIME_DIR=/run/user/%d DBUS_SESSION_BUS_ADDRESS="
        "unix:path=/run/user/%d/bus systemctl --user is-active "
        "devin-watchdog.timer 2>/dev/null || true" % (uid, uid))
    timer = out.splitlines()[0].strip() if out else ""
    return {"autorestart_flag": flag, "timer_state": timer or "unknown",
            "timer_active": timer == "active"}


def worktree_scan(min_age_hours=1):
    """Linked git worktrees under /tmp: size, cleanliness, pushed state.

    Only `.git` FILES count (linked worktrees) — `.git` dirs are clones,
    which may be intentional and are never reap candidates.
    """
    rows = []
    cutoff = time.time() - min_age_hours * 3600
    for g in sorted(glob.glob("/tmp/*/.git")):
        wt = os.path.dirname(g)
        if not os.path.isfile(g):
            continue
        try:
            if os.path.getmtime(wt) > cutoff:
                rows.append({"path": wt, "skip": "too-new",
                             "size_kb": 0, "dirty": -1, "pushed": ""})
                continue
        except OSError:
            pass
        size_out, _ = sh("du -sk %s 2>/dev/null | head -1" %
                         subprocess.list2cmdline([wt]))
        size_kb = 0
        m = re.match(r"(\d+)", size_out)
        if m:
            size_kb = int(m.group(1))
        dirty_out, _ = sh("git -C %s status --porcelain 2>/dev/null | "
                          "wc -l" % subprocess.list2cmdline([wt]))
        dirty = int(dirty_out.strip() or -1)
        remote, _ = sh("git -C %s branch -r --contains HEAD 2>/dev/null | "
                       "head -1" % subprocess.list2cmdline([wt]))
        pushed = bool(remote.strip())
        rows.append({"path": wt, "size_kb": size_kb, "dirty": dirty,
                     "pushed": pushed,
                     "reapable": dirty == 0 and pushed})
    return rows


def gpu_pin_state():
    if not os.path.exists(ARGV_JSON):
        return "absent"
    try:
        txt = open(ARGV_JSON, errors="ignore").read()
    except OSError:
        return "unreadable"
    return ("pinned" if re.search(
        r'(?m)^\s*"disable-hardware-acceleration"\s*:\s*true', txt)
        else "drifted")


def main():
    uid = os.getuid()
    env = "XDG_RUNTIME_DIR=/run/user/%d DBUS_SESSION_BUS_ADDRESS=" \
          "unix:path=/run/user/%d/bus " % (uid, uid)

    procs_out, _ = sh("pgrep -fc 'devin-desktop' || true")
    try:
        procs = int(procs_out.splitlines()[0])
    except (ValueError, IndexError):
        procs = -1
    installed = os.path.exists(DESKTOP_BIN) or bool(sh("which devin-desktop")[0])

    wd = watchdog_state()
    watchdog_ok = wd["autorestart_flag"] and wd["timer_active"]

    fstype, tmp_pct = tmp_usage()
    write_ok, write_err = tmp_write_test()

    mem = read_meminfo()
    mem_avail_mb = mem.get("MemAvailable", 0) // 1024
    swap_total = mem.get("SwapTotal", 0)
    swap_free = mem.get("SwapFree", 0)
    swap_used_pct = (100 * (swap_total - swap_free) // swap_total
                     if swap_total else 0)

    dirs = log_dirs_recent(24)
    codes, quota_fatal = renderer_code_counts(dirs)
    c132 = codes.get("132", 0)
    oom9 = codes.get("9", 0)

    wts = worktree_scan()
    reapable = [w for w in wts if w.get("reapable")]
    wt_kb = sum(w.get("size_kb", 0) for w in wts)
    wt_mb = wt_kb // 1024

    gpu = gpu_pin_state()
    janitor_present = os.path.exists("/usr/local/sbin/chaba-tmp-janitor.sh")

    mem_pressure = mem_avail_mb < 4096 or swap_used_pct > 75
    crash_pressure = c132 >= 2 and mem_pressure

    # --- classify: first match wins ---
    sig, sub, detail = "HEALTHY", "none", "no stress signature"
    if not installed:
        sig, sub, detail = "NOT_INSTALLED", "report-only", \
            "devin-desktop binary not found"
    elif procs <= 0:
        if watchdog_ok:
            sig, sub, detail = "APP_DEAD", "none-watchdog-owns", \
                "0 procs; watchdog autorestart armed — it owns relaunch " \
                "(30min cooldown may delay)"
        else:
            sig, sub, detail = "APP_DEAD_WATCHDOG_DEAD", "watchdog-restore", \
                "0 procs AND watchdog safety net dead " \
                "(flag=%s timer=%s)" % (wd["autorestart_flag"],
                                        wd["timer_state"])
    elif not watchdog_ok:
        sig, sub, detail = "WATCHDOG_DEGRADED", "watchdog-restore", \
            "app running but autorestart flag=%s timer=%s — next crash " \
            "leaves it dead" % (wd["autorestart_flag"], wd["timer_state"])
    elif not write_ok:
        sig, sub, detail = "EDQUOT", "tmp-janitor-force", \
            "/tmp write test failed: %s (quota/disk exhaustion — " \
            "Chromium font_data_service FATAL class)" % write_err
    elif quota_fatal > 0:
        sig, sub, detail = "EDQUOT", "tmp-janitor-force", \
            "%d 'Disk quota exceeded' FATAL(s) in <24h logs" % quota_fatal
    elif crash_pressure:
        if reapable:
            sub = "worktree-reap"
            detail = ("code-132 x%d + mem pressure (avail=%dMiB "
                      "swap=%d%%); %d clean+pushed /tmp worktree(s) "
                      "~%dMiB are the reclaim target"
                      % (c132, mem_avail_mb, swap_used_pct,
                         len(reapable), wt_mb))
        elif tmp_pct >= 50:
            sub = "tmp-janitor-force"
            detail = ("code-132 x%d + mem pressure; no reapable "
                      "worktrees, /tmp at %d%%" % (c132, tmp_pct))
        else:
            sub = "mem-relief-manual"
            detail = ("code-132 x%d + mem pressure (avail=%dMiB "
                      "swap=%d%%) but nothing safe to auto-reap — "
                      "close memory hogs (chrome/antigravity)" %
                      (c132, mem_avail_mb, swap_used_pct))
        sig = "MEM_PRESSURE"
    elif reapable or wt_mb >= 1024 or len(wts) >= 3:
        sig = "TMPFS_WORKTREE_PRESSURE"
        if reapable:
            sub = "worktree-reap"
            detail = ("%d clean+pushed /tmp worktree(s) ~%dMiB — "
                      "tmpfs+swap reclaim" % (len(reapable), wt_mb))
        else:
            sub = "report-only"
            detail = ("%d /tmp worktree(s) ~%dMiB but none clean+pushed "
                      "— manual review" % (len(wts), wt_mb))
    elif tmp_pct >= 75:
        sig, sub, detail = "TMP_PRESSURE", "tmp-janitor-force", \
            "/tmp at %d%% (tmpfs=%s)" % (tmp_pct, fstype)

    recommendation = {
        "none": "no action",
        "none-watchdog-owns": "watchdog will relaunch; if it stays dead "
                              ">30min check devin-watchdog.timer",
        "watchdog-restore": "touch ~/.config/devin/watchdog-autorestart "
                            "and verify devin-watchdog.timer is active",
        "tmp-janitor-force": "run chaba-tmp-janitor.sh with "
                             "TMP_JANITOR_HIGH_PCT=1 TARGET_PCT=20 "
                             "MIN_AGE_HOURS=6 (respects .git protection)",
        "worktree-reap": "run devin-triage-reap-worktrees.sh — removes "
                         "only clean+pushed linked worktrees",
        "mem-relief-manual": "reduce memory: chrome tabs (Memory Saver "
                             "deployed), antigravity-ide, rclone mounts",
        "report-only": "review listed worktrees manually",
    }.get(sub, "")

    verdict = {
        "host": os.uname().nodename,
        "signature": sig,
        "subline": sub,
        "detail": detail,
        "recommendation": recommendation,
        "facts": {
            "procs": procs, "installed": installed,
            "watchdog": wd, "tmp_fstype": fstype, "tmp_pct": tmp_pct,
            "tmp_write_ok": write_ok,
            "mem_avail_mb": mem_avail_mb,
            "swap_used_pct": swap_used_pct,
            "renderer_codes_24h": codes, "oom9_24h": oom9,
            "code132_24h": c132, "quota_fatal_24h": quota_fatal,
            "janitor_present": janitor_present,
            "gpu_pin": gpu,
        },
        "worktrees": wts,
    }
    print("TRIAGE_JSON:" + json.dumps(verdict))
    return 0


if __name__ == "__main__":
    sys.exit(main())
