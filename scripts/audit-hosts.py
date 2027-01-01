#!/usr/bin/env python3
"""Snapshot service and resource state for a Chaba host and diff against SSOT."""

import argparse
import datetime
import fnmatch
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent / "board"))
import card_io

# Units in the user session that are desktop/OS plumbing, not fleet
# services — unexpected-running skips these (host-level extras go in the
# SSOT `allowed_running` list, fnmatch globs allowed).
USER_SESSION_NOISE = re.compile(
    r"^(init\.scope|session-.*|run-.*|app-.*|dbus\.service|at-spi-.*|"
    r"gcr-ssh-agent.*|gnome-keyring.*|gpg-agent.*|gvfs-.*|mpris.*|"
    r"pipewire.*|wireplumber.*|xdg-.*|filter-chain.*|plasma-.*|"
    r"org\.gnome.*|org\.freedesktop.*|gsd-.*|evolution.*|tracker.*|"
    r"ssh-agent.*|snap\..*|pk-.*|colord.*|obex.*|speech-dispatcher.*|"
    r"kdeconnect.*|gnome-remote.*|rygel.*|systemd-.*|dconf\.service|"
    r"localsearch.*|xfce4-notifyd.*|xfconfd.*|gnome-session-.*|"
    r"chrome-remote-desktop-environment.*|podman-user-wait.*|"
    r"screen-timeout-daemon.*|devin-task-.*|"
    r"[0-9a-f]{40,64}(-[0-9a-f]{8,20})?\.service)$")

# Podman/systemd hash-named transient units — a 40-64 hex name is never a
# declared fleet service (matches in either scope). Covers .service and .timer.
HASH_UNIT_RE = re.compile(
    r"^[0-9a-f]{40,64}(-[0-9a-f]{8,20})?\.(service|timer)$")

# Distro/OS-managed timers: apt, logrotate, sysstat, fstrim, snap, Ubuntu
# insights, etc. They are host plumbing, not fleet placement contract units —
# declaring them would create permanent "expected missing" noise on every
# host. Keep this list in sync with os_timer_re in
# ansible/playbooks/audit-fleet-services.yml (the Ansible engine mirrors it).
OS_TIMER_RE = re.compile(
    r"^(anacron|apport-autoreport|apt-daily|apt-daily-upgrade|"
    r"dailyaidecheck|dpkg-db-backup|e2scrub_all|fstrim|fwupd-refresh|"
    r"launchpadlib-cache-clean|logrotate|lynis|man-db|motd-news|"
    r"phpsessionclean|plocate-updatedb|podman-auto-update|"
    r"snap\.firmware-updater\.firmware-notifier|snapd\.snap-repair|"
    r"sysstat-collect|sysstat-rotate|sysstat-summary|"
    r"systemd-tmpfiles-clean|ua-timer|ubuntu-insights-collect|"
    r"ubuntu-insights-upload|update-notifier-download|"
    r"update-notifier-motd|xfs_scrub_all)\.timer$")

# System-scope units are too numerous to whitelist — flag only units that
# *look* fleet-managed (a stale fleet unit at system scope still surfaces).
FLEET_SYS_RE = re.compile(
    r"(chaba|ada[-_.]|home-?assist|michael|ollama|mddb|vcast|go2rtc|nest|jev|"
    r"kanban|cms|mcp[-_.]|cloudflared|cast-|camwall|sunsynk|devin|litellm|"
    r"openjev|caddy|rclone|notebooklm|workflows|yomi|obsidian|input-bridge|"
    r"barrier|gods-eye|gev[-_.]|playwright|yolo|xmeye|vms|raceman|helm|"
    r"node-red|dnsmasq|gesture|plug-watch|secrets-console|status-data|"
    r"trade-api|websockify|xvfb|bserver|redis|postgres|weaviate)")

# Failed units that are generic desktop/OS flakiness on essentially every
# Linux host — never a fleet signal.
FAILED_NOISE = re.compile(
    r"^(apport.*|NetworkManager-wait-online.*|xdg-desktop-portal.*|"
    r"xfce4-notifyd.*|snapd\..*|grub-initrd-fallback.*)$")

# macOS launchd labels that are OS plumbing or vendor updaters — the
# launchd inventory sees every third-party agent on the box, so the
# ubiquitous desktop noise is filtered here; fleet leftovers still need
# expected_services / allowed_running declarations.
MACOS_LAUNCHD_NOISE = re.compile(
    r"^(com\.apple\.|application\.|com\.adobe\.|com\.microsoft\.|"
    r"com\.google\.|com\.telemetry\.agent|com\.openssh\.ssh-agent|"
    r"com\.teamviewer\.|devin-task-.*|runner-task-.*)")

# Process scan on macOS — deliberately tighter than FLEET_SYS_RE (which is
# tuned for systemd unit names and false-positives on app arguments like
# "mcp_"/"gesture"): only service-shaped command patterns count.
FLEET_PROC_RE = re.compile(
    r"(ollama serve|llama-server|runner-agent|kk_mac_lane_worker|"
    r"nest-worker|ada-nest-heartbeat|\bmddb\b|jev serve|go2rtc|"
    r"homeassistant|home-assistant|notebooklm|\bobsidian\b|\byomi\b|"
    r"litellm|cloudflared|\bcaddy\b)")

ESCALATE_H = 12

REPO_ROOT = Path(__file__).resolve().parents[1]
SSOT_DEFAULT = REPO_ROOT / "docs" / "ssot" / "infrastructure" / "ssot.audit.hosts.yml"
OUTPUT_DIR_DEFAULT = REPO_ROOT / "reports" / "audit-hosts"
JOBS_MANIFEST = REPO_ROOT / "docs" / "ssot" / "infrastructure" / "ssot.jobs.yml"

_RENDER_JOBS = None


def _render_jobs_mod():
    """Lazy import of scripts/render-jobs.py (dash-named -> importlib).
    Owns the job->unit mapping; audit consumes its expected_services
    derivation so 'declared' means declared-in-ssot.jobs.yml, not
    hand-copied into the audit census (AUD-1673)."""
    global _RENDER_JOBS
    if _RENDER_JOBS is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "render_jobs", REPO_ROOT / "scripts" / "render-jobs.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["render_jobs"] = mod
        spec.loader.exec_module(mod)
        _RENDER_JOBS = mod
    return _RENDER_JOBS


def _merge_job_expectations(ssot: dict) -> dict:
    """Fold ssot.jobs.yml-derived expected_services into the audit doc.
    Failure is non-fatal — a missing/broken jobs manifest must not take
    down the whole audit; the hand census still applies."""
    try:
        rj = _render_jobs_mod()
        man = rj.load_manifest(JOBS_MANIFEST)
        return rj.merge_expected_services(ssot, man)
    except Exception as e:
        print(f"warn: job-derived expected_services merge skipped ({e})",
              file=sys.stderr)
        return ssot

HOSTS = {
    "tony-dell": {"tailnet": "tony-dell", "os": "linux", "user": "tony"},
    "tony-omen": {"tailnet": "tony-omen", "os": "linux", "user": "tony"},
    "mn01": {"tailnet": "mn01", "os": "linux", "user": "tony"},
    "idc02": {"tailnet": "idc02", "os": "linux", "user": "tony"},
    "idc03": {"tailnet": "idc03", "os": "linux", "user": "tony"},
    "con01": {"tailnet": "con01", "os": "linux", "user": "tony"},
    "macbook": {"tailnet": "tony-macbook", "os": "linux", "user": "tony"},
    "kk-mac": {"tailnet": "kk-mac", "os": "macos", "user": "kkkakk"},
}


def run_local(cmd: str, timeout: int = 30) -> tuple[int, str, str]:
    return _run(["bash", "-c", cmd], timeout)


def run_ssh(host: str, cmd: str, timeout: int = 60) -> tuple[int, str, str]:
    cfg = HOSTS[host]
    # Try the tailnet name first — ssh config / MagicDNS resolve it and the
    # host key is usually in known_hosts under the name. Raw IPs often fail
    # host-key verification (mn01 does).
    target = cfg["tailnet"]
    ssh_cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
               f"{cfg['user']}@{target}", cmd]
    out, err, rc = _run(ssh_cmd, timeout)
    if rc == 0 or out.strip():
        return out, err, rc
    try:
        ip = subprocess.run(
            ["tailscale", "ip", "-4", cfg["tailnet"]],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        # Fall back to tailnet hostname if tailscale binary is missing
        ip = cfg["tailnet"]
    if ip == target:
        return out, err, rc
    ssh_cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
               f"{cfg['user']}@{ip}", cmd]
    return _run(ssh_cmd, timeout)


def _run(cmd: list[str], timeout: int) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.stdout, p.stderr, p.returncode
    except subprocess.TimeoutExpired as e:
        return e.stdout or "", e.stderr or "", 124


# Remote probe for launcher integrity — runs under the login user's
# python3 (fleet Linux hosts all have it; ansible itself needs it).
# Output lines:
#   D|name|target            dangling symlink under ~/.local/bin
#   E|file|status|fragile|exe  .desktop Exec first-token check
#                            (scans ~/.local/share/applications,
#                            ~/Desktop and ~/*.desktop)
#                            status = ok|missing, fragile = cascade|""
#   @@NOPY@@                 remote python3 missing (probe skipped)
_LAUNCHER_INTEGRITY_PROBE = r'''
command -v python3 >/dev/null 2>&1 || { echo '@@NOPY@@'; exit 0; }
python3 - <<'PYEOF'
import glob
import os
import shlex
import shutil

home = os.path.expanduser("~")
bindir = os.path.join(home, ".local", "bin")
try:
    for name in sorted(os.listdir(bindir)):
        p = os.path.join(bindir, name)
        if os.path.islink(p) and not os.path.exists(p):
            print("D|%s|%s" % (name, os.readlink(p)))
except OSError:
    pass

# PATH for bare-command Exec resolution: augment the ssh PATH with the
# dirs a graphical session actually has.
path = os.environ.get("PATH", "") + ":" + bindir \
    + ":/usr/local/bin:/usr/bin:/bin"

desktop_globs = [
    os.path.join(home, ".local", "share", "applications", "*.desktop"),
    os.path.join(home, "Desktop", "*.desktop"),
    os.path.join(home, "*.desktop"),
]
desktop_files = []
for g in desktop_globs:
    desktop_files.extend(glob.glob(g))
for d in sorted(set(desktop_files)):
    exe = None
    try:
        with open(d, errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith("Exec="):
                    exe = line[5:]
                    break
    except OSError:
        continue
    if exe is None:
        continue
    try:
        toks = shlex.split(exe, comments=False)
    except ValueError:
        toks = exe.split()
    i = 0
    if toks and os.path.basename(toks[0]) == "env":
        i = 1
        while i < len(toks) and (toks[i].startswith("-")
                                 or "=" in toks[i]):
            i += 1
    if i >= len(toks):
        continue
    target = toks[i]
    if target.startswith("/"):
        ok = os.path.exists(target)
    else:
        ok = bool(shutil.which(target, path=path))
    flag = "cascade" if "/CascadeProjects/" in target else ""
    print("E|%s|%s|%s|%s" % (
        os.path.basename(d), "ok" if ok else "missing", flag, target))
PYEOF
'''


def linux_services(host: str, ssh: bool) -> dict:
    def _run(cmd: str, timeout: int = 30):
        return run_ssh(host, cmd, timeout) if ssh else run_local(cmd, timeout)
    run = _run
    active, _err_active, _ = run(
        r"systemctl --user list-units --no-pager --plain | grep -E '\.(service|scope|timer|socket)' | awk '{print $1, $3}'"
    )
    active_sys, _err_active_sys, _ = run(
        r"systemctl list-units --state=active --no-pager --plain | grep -E '\.(service|scope|timer|socket)' | awk '{print $1, $3}'"
    )
    failed_user, _err_user, _ = run(
        r"systemctl --user list-units --failed --no-pager --plain | grep -E '\.(service|scope)' | awk '{print $1}'"
    )
    failed_sys, _err_sys, _ = run(
        r"systemctl list-units --failed --no-pager --plain | grep -E '\.(service|scope)' | awk '{print $1}'"
    )
    # Unit-file existence probe — list-units only shows loaded units, so
    # timer/manual-triggered oneshots read "missing" between fires. The
    # `type: oneshot` census entries diff against this instead (masked
    # still counts as absent — a masked oneshot can never fire).
    unit_files_user, _err_uf, _ = run(
        r"systemctl --user list-unit-files --no-pager --plain | awk '{print $1, $2}'"
    )
    unit_files_sys, _err_ufs, _ = run(
        r"systemctl list-unit-files --no-pager --plain | awk '{print $1, $2}'"
    )
    free, _err_free, _ = run("free -h | grep -E '^Mem:|^Swap:'")
    df, _err_df, _ = run("df -h / | tail -1")
    uptime, _err_uptime, _ = run("uptime")
    ps, _err_ps, _ = run("ps -eo pid,%mem,%cpu,comm --sort=-%mem | head -10")
    oom_user, _err_oom_user, _ = run(
        "journalctl --user --since '-24 hours ago' --no-pager -o cat 2>/dev/null | grep -ciF 'OOM killer'"
    )
    oom_sys, _err_oom_sys, _ = run(
        "journalctl --since '-24 hours ago' --no-pager -o cat 2>/dev/null | grep -ciE 'oom-kill|OOM killer|Out of memory'"
    )
    # ~/.local/bin census probe (local-bin drift guard, card
    # local-bin-census-inventory-local-bin-fle-68ebd7): type + sha256
    # (<=64MiB) + size + shebang for the unmanaged-script check in
    # diff_against_ssot. Symlinks emit their target, never followed.
    local_bin, _err_lb, _ = run(
        "cd ~/.local/bin 2>/dev/null && for f in *; do "
        "[ -e \"$f\" ] || [ -L \"$f\" ] || continue; "
        "if [ -L \"$f\" ]; then printf 'L|%s|%s\\n' \"$f\" \"$(readlink \"$f\")\"; "
        "elif [ -f \"$f\" ]; then "
        "sz=$(stat -c%s \"$f\"); "
        "if [ \"$sz\" -lt 67108864 ]; then h=$(sha256sum \"$f\" | cut -d' ' -f1); "
        "else h=-; fi; "
        "if [ \"$(head -c2 \"$f\" 2>/dev/null)\" = '#!' ]; then "
        "sb=$(head -1 \"$f\" | cut -c1-200); else sb=-; fi; "
        "printf 'F|%s|%s|%s|%s\\n' \"$f\" \"$h\" \"$sz\" \"$sb\"; fi; done"
    )
    # Unit->script refs: which ~/.local/bin basenames each on-disk unit
    # file (user + system) points at. The drift guard intersects these
    # with the host's declared expected_services — catches scripts like
    # sidecar-collector whose unit is declared in ssot.audit.hosts.yml
    # but has no ssot.jobs/services ExecStart trail.
    local_bin_refs, _err_lbr, _ = run(
        "for d in ~/.config/systemd/user /etc/systemd/system; do "
        "[ -d \"$d\" ] || continue; "
        "for u in \"$d\"/*.service \"$d\"/*.timer \"$d\"/*.path; do "
        "[ -f \"$u\" ] || continue; "
        "un=$(basename \"$u\"); "
        "grep -oE '/\\.local/bin/[^ ]+' \"$u\" 2>/dev/null | "
        "while read -r p; do printf 'R|%s|%s\\n' "
        "\"$(basename \"$p\")\" \"$un\"; done; "
        "done; done | sort -u"
    )
    # Boot contract probes (card audit-gap-boot-target-display-manager):
    # get-default catches a seat host silently on multi-user.target (the
    # 2026-12-02 tony-omen text-screen incident — no service delta fires
    # for that); display-manager.service is the DM-agnostic alias.
    boot_target, _err_bt, _ = run("systemctl get-default")
    display_manager, _err_dm, _ = run(
        "systemctl is-active display-manager.service")

    # Launcher integrity probe (card
    # audit-dangling-desktop-launcher-paths): the 2026-12-22 Chrome icon
    # sat dead ~3 weeks because a ~/.local/bin symlink dangled into the
    # retired scripts/mcp-scripts tree — a click is a SILENT no-op, no
    # service delta ever fires. Checks (a) every symlink under
    # ~/.local/bin resolves, (b) every Exec= first-token path in user
    # .desktop files (~/.local/share/applications, ~/Desktop, ~)
    # resolves, (c) flags Exec
    # paths into ~/CascadeProjects/* (mutable checkouts — the fragile
    # class that caused the incident).
    launcher_integrity, _err_li, _ = run(_LAUNCHER_INTEGRITY_PROBE,
                                         timeout=60)

    return {
        "active_user_services": _parse_kv(active),
        "active_system_services": _parse_kv(active_sys),
        "failed_user_services": _parse_list(failed_user),
        "failed_system_services": _parse_list(failed_sys),
        "unit_files_user": _parse_unit_files(unit_files_user),
        "unit_files_system": _parse_unit_files(unit_files_sys),
        "oom_kills_24h": {"user": _to_int(oom_user), "system": _to_int(oom_sys)},
        "boot_target": boot_target.strip(),
        "display_manager": display_manager.strip(),
        "memory": _parse_free(free),
        "disk": _parse_df(df),
        "load": _parse_uptime(uptime),
        "uptime": _raw_uptime(uptime),
        "top_processes": _parse_ps(ps),
        "local_bin": _parse_local_bin(local_bin),
        "local_bin_unit_refs": _parse_local_bin_refs(local_bin_refs),
        "launcher_integrity": _parse_launcher_integrity(launcher_integrity),
    }


def _parse_local_bin(text: str) -> dict:
    """Parse the ~/.local/bin probe dump -> {name: entry}.

    Lines: 'L|name|target' for symlinks, 'F|name|sha256|size|shebang'
    for regular files (sha256 is '-' when the file exceeded the 64MiB
    probe cap). shebang keeps everything after the 4th '|' verbatim.
    """
    out = {}
    for line in (text or "").splitlines():
        if line.startswith("L|"):
            parts = line.split("|", 2)
            if len(parts) == 3 and parts[1]:
                out[parts[1]] = {"type": "link",
                                 "link_target": parts[2],
                                 "size": None, "sha256": None,
                                 "shebang": None}
        elif line.startswith("F|"):
            parts = line.split("|", 4)
            if len(parts) < 5:
                continue
            _, name, sha, size, sb = parts
            try:
                sz = int(size)
            except ValueError:
                sz = None
            out[name] = {"type": "file",
                         "sha256": None if sha in ("-", "") else sha,
                         "size": sz,
                         "shebang": sb if sb.startswith("#!") else None}
    return out


def _parse_launcher_integrity(text: str) -> dict:
    """Parse the launcher-integrity probe ->
    {dangling_links: [{name, target}], desktop_exec: [{file, status,
    fragile, exec}], python_missing: bool}."""
    out = {"dangling_links": [], "desktop_exec": [], "python_missing": False}
    for line in (text or "").splitlines():
        if line.strip() == "@@NOPY@@":
            out["python_missing"] = True
        elif line.startswith("D|"):
            f = line.split("|", 2)
            if len(f) == 3 and f[1]:
                out["dangling_links"].append({"name": f[1], "target": f[2]})
        elif line.startswith("E|"):
            f = line.split("|", 4)
            if len(f) == 5 and f[1]:
                out["desktop_exec"].append({
                    "file": f[1], "status": f[2],
                    "fragile": f[3] == "cascade", "exec": f[4]})
    return out


def _parse_local_bin_refs(text: str) -> dict:
    """Parse the unit->script probe -> {script_name: [unit_name, ...]}.

    Lines: 'R|script|unit' (one per unit file / script basename pair,
    already deduped by sort -u on the remote side).
    """
    out = {}
    for line in (text or "").splitlines():
        if not line.startswith("R|"):
            continue
        parts = line.split("|", 2)
        if len(parts) == 3 and parts[1] and parts[2]:
            units = out.setdefault(parts[1], [])
            if parts[2] not in units:
                units.append(parts[2])
    return out


# One remote pass that enumerates the launchd surface an unprivileged
# ssh user can actually see. `launchctl list` only covers the CALLER's
# gui domain — the OPS-1018 miss (adanest's ollama ran undeclared for
# weeks) happened because nothing looked at other domains. What works
# without sudo (verified on kk-mac 2026-11-24):
#   - `launchctl print system/<label>` answers for /Library/LaunchDaemons
#   - /Library/Launch{Daemons,Agents} + /Users/*/Library/LaunchAgents
#     plist files are world-readable — on-disk intent even when the
#     domain can't be printed (gui/<other-uid> is denied unprivileged)
#   - `ps -axo user,pid,command` sees every user's processes — the
#     undeclared-process safety net
# `sudo -n` is attempted once; hosts with passwordless sudo get real
# per-user `launchctl print gui/<uid>` state.
_MACOS_INVENTORY = r"""
echo '@@USERS@@'
dscl . list /Users UniqueID 2>/dev/null
echo '@@DAEMONS@@'
for f in /Library/LaunchDaemons/*.plist; do
  [ -e "$f" ] || continue
  l=$(plutil -extract Label raw "$f" 2>/dev/null || basename "$f" .plist)
  st=$(launchctl print "system/$l" 2>/dev/null \
       | awk -F'= *' '/state =/{print $2; exit}')
  echo "$l|${st:-plist}"
done
echo '@@SYSAGENTS@@'
for f in /Library/LaunchAgents/*.plist; do
  [ -e "$f" ] || continue
  case "$f" in *.bak*) continue;; esac
  l=$(plutil -extract Label raw "$f" 2>/dev/null || basename "$f" .plist)
  echo "$l"
done
echo '@@USERAGENTS@@'
dscl . list /Users UniqueID 2>/dev/null | awk '$2>=500 {print $1}' \
| while read -r u; do
    for f in "/Users/$u/Library/LaunchAgents"/*.plist; do
      [ -e "$f" ] || continue
      case "$f" in *.bak*) continue;; esac
      l=$(plutil -extract Label raw "$f" 2>/dev/null || basename "$f" .plist)
      echo "$u|$l"
    done
  done
"""


def _parse_macos_inventory(text: str) -> dict:
    """Split the @@SECTION@@ inventory dump into per-section line lists."""
    sections, cur = {}, None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("@@") and line.endswith("@@"):
            cur = line.strip("@")
            sections[cur] = []
        elif cur and line:
            sections[cur].append(line)
    return sections


def _macos_launchd(run, caller_uid: int, launch: str) -> tuple[list[dict], list[dict], list[dict]]:
    """Return (active_user_services, active_system_services, launchd_services).

    Unit names are domain-qualified — `system/<label>`,
    `gui/<uid>/<label>`, `useragent/<user>/<label>`, `sysagent/<label>` —
    so expected_services can match a bare label in any domain via the
    suffix rule in _is_present. `state` is "active" (running now),
    "loaded" (registered, not running — interval agents), or "plist"
    (on disk, not confirmed loaded). Only active/loaded units feed the
    active_*_services lists the expected/absent diff consumes.
    """
    caller_labels = set()
    caller_entries = []
    for line in launch.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        pid, label = parts[0], parts[-1]
        state = "active" if pid != "-" else "loaded"
        caller_labels.add(label)
        caller_entries.append(
            {"unit": f"gui/{caller_uid}/{label}", "state": state})

    inv, _e2, _ = run(_MACOS_INVENTORY, timeout=60)
    sec = _parse_macos_inventory(inv)

    services = {e["unit"]: dict(e, source="launchctl")
                for e in caller_entries}

    for line in sec.get("DAEMONS", []):
        label, _, st = line.partition("|")
        if not label:
            continue
        unit = f"system/{label}"
        # a successful print means the job is loaded; only "running"
        # is continuously active (interval agents show not running)
        state = "plist" if not st.strip() else \
            ("active" if st.strip() == "running" else "loaded")
        services.setdefault(unit, {"unit": unit, "state": state,
                                   "source": "plist+print"})

    for label in sec.get("SYSAGENTS", []):
        if label in caller_labels:
            continue   # already covered as gui/<uid>/<label>
        unit = f"sysagent/{label}"
        services.setdefault(unit, {"unit": unit, "state": "plist",
                                   "source": "plist"})

    uid_by_name = {}
    for line in sec.get("USERS", []):
        parts = line.split()
        if len(parts) >= 2:
            try:
                uid_by_name[parts[0]] = int(parts[1])
            except ValueError:
                continue

    useragents = []   # (user, label) — resolved to uid below if sudo exists
    for line in sec.get("USERAGENTS", []):
        user, _, label = line.partition("|")
        if not label or uid_by_name.get(user) == caller_uid and \
                label in caller_labels:
            continue
        unit = f"useragent/{user}/{label}"
        services.setdefault(unit, {"unit": unit, "state": "plist",
                                   "source": "plist"})
        useragents.append((user, label))

    # sudo -n upgrade: passwordless sudo lets us print other users' gui
    # domains for real loaded/running state (plist stays the fallback).
    # Only labels discovered on disk are queried — no domain-wide dump.
    sudo_ok, _e3, _ = run("sudo -n true 2>/dev/null && echo ok")
    if "ok" in sudo_ok:
        for user, label in useragents:
            uid = uid_by_name.get(user)
            if not uid or uid == caller_uid:
                continue
            out, _e4, _ = run(
                f"sudo -n launchctl print gui/{uid}/{label} 2>/dev/null")
            m = re.search(r"state = (\w[\w ]*)", out)
            if not m:
                continue
            unit = f"gui/{uid}/{label}"
            state = "active" if m.group(1).strip() == "running" else "loaded"
            services[unit] = {"unit": unit, "state": state,
                              "source": "sudo-print"}
            old = f"useragent/{user}/{label}"
            if old in services:
                del services[old]

    launchd_services = sorted(services.values(), key=lambda s: s["unit"])
    active_user = [s for s in launchd_services
                   if not s["unit"].startswith("system/")
                   and s["state"] in ("active", "loaded")]
    active_sys = [s for s in launchd_services
                  if s["unit"].startswith("system/")
                  and s["state"] in ("active", "loaded")]
    return active_user, active_sys, launchd_services


def _parse_fleet_processes(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3:
            continue
        user, pid, cmd = parts
        if FLEET_PROC_RE.search(cmd):
            out.append({"user": user, "pid": pid, "command": cmd.strip()})
    return out


def macos_services(host: str, ssh: bool) -> dict:
    def _run(cmd: str, timeout: int = 30):
        return run_ssh(host, cmd, timeout) if ssh else run_local(cmd, timeout)
    run = _run
    caller_uid = _to_int(run("id -u")[0]) or 501
    # NB: `sed '1,/^PID/d'` is WRONG here — sed range-end regexes aren't
    # tested on the range's first line, so it deletes to EOF on macOS.
    # tail -n +2 drops the header portably. Retry once on empty —
    # launchctl list is occasionally flaky over non-interactive ssh.
    launch, _err_launch, _ = run("launchctl list | tail -n +2")
    if not launch.strip():
        launch, _err_launch, _ = run("launchctl list | tail -n +2")
    active_user, active_sys, launchd = _macos_launchd(run, caller_uid, launch)
    vm, _err_vm, _ = run("vm_stat | head -10")
    df, _err_df, _ = run("df -h / | tail -1")
    uptime, _err_uptime, _ = run("uptime")
    ps, _err_ps, _ = run("ps -ax -o pid,%mem,command -r | head -10")
    ps_all, _err_psa, _ = run("ps -axo user=,pid=,command=")

    return {
        "active_services": _parse_launchctl(launch),
        "active_user_services": active_user,
        "active_system_services": active_sys,
        "launchd_services": launchd,
        "fleet_processes": _parse_fleet_processes(ps_all),
        "vm_stat": _parse_vm_stat(vm),
        "disk": _parse_df(df),
        "load": _parse_uptime(uptime),
        "uptime": _raw_uptime(uptime),
        "top_processes": _parse_ps(ps),
    }


def _parse_kv(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2:
            out.append({"unit": parts[0], "state": parts[1]})
    return out


def _parse_list(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _parse_unit_files(text: str) -> dict:
    """`list-unit-files --plain` 'name state' lines -> {unit: state}."""
    out = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and "." in parts[0]:
            out[parts[0]] = parts[1]
    return out


def _to_int(text: str) -> int:
    try:
        return int(text.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return 0


def _parse_free(text: str) -> dict:
    m = {}
    for line in text.splitlines():
        if line.startswith("Mem:"):
            parts = line.split()
            m = {
                "total": parts[1],
                "used": parts[2],
                "free": parts[3],
                "shared": parts[4] if len(parts) > 4 else None,
                "buff_cache": parts[5] if len(parts) > 5 else None,
                "available": parts[6] if len(parts) > 6 else None,
            }
    return m


def _parse_df(text: str) -> dict:
    parts = text.split()
    if len(parts) >= 6:
        return {
            "filesystem": parts[0],
            "size": parts[1],
            "used": parts[2],
            "available": parts[3],
            "percent": parts[4].rstrip("%"),
            "mount": parts[5],
        }
    return {}


def _parse_uptime(text: str) -> dict:
    m = re.search(r"load average:\s+([0-9.]+),\s+([0-9.]+),\s+([0-9.]+)", text)
    if m:
        return {"1m": float(m.group(1)), "5m": float(m.group(2)), "15m": float(m.group(3))}
    return {}


def _raw_uptime(text: str) -> str:
    m = re.search(r"up\s+(.+?),\s*\d+\s*user", text)
    return m.group(1).strip() if m else text.strip().split("\n")[0]


def _parse_ps(text: str) -> list[str]:
    lines = text.splitlines()
    return [line.strip() for line in lines if not line.lstrip().startswith("PID")]


def _parse_launchctl(text: str) -> list[str]:
    return [line.strip().split()[-1] for line in text.splitlines() if line.strip()]


def _parse_vm_stat(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def _is_local(host: str) -> bool:
    try:
        hn = subprocess.run(["hostname", "-s"], capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        hn = ""
    return bool(hn) and hn.split(".")[0].lower() == host.lower()


_CODE_CHECKOUT_SCRIPT = r'''
TO=""
command -v timeout >/dev/null 2>&1 && TO="timeout 25"
probe() {
  i="$1"; d="$2"; ref="$3"
  if [ ! -d "$d/.git" ]; then
    printf 'CO|%s|missing||||||\n' "$i"
    return
  fi
  ( cd "$d" && GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="ssh -o BatchMode=yes" $TO git fetch -q --no-tags origin ) >/dev/null 2>&1 || true
  head=$(git -C "$d" rev-parse --short HEAD 2>/dev/null)
  om=$(git -C "$d" rev-parse --short "$ref" 2>/dev/null)
  if [ -z "$om" ]; then
    printf 'CO|%s|noref||||||\n' "$i"
    return
  fi
  br=$(git -C "$d" branch --show-current 2>/dev/null)
  behind=$(git -C "$d" rev-list --count "HEAD..$ref" 2>/dev/null)
  ahead=$(git -C "$d" rev-list --count "$ref..HEAD" 2>/dev/null)
  gd=$(git -C "$d" rev-parse --absolute-git-dir 2>/dev/null)
  inp=""
  if [ -n "$gd" ]; then
    for n in rebase-merge rebase-apply MERGE_HEAD CHERRY_PICK_HEAD; do
      [ -e "$gd/$n" ] && inp="${inp}${n} "
    done
  fi
  printf 'CO|%s|ok|%s|%s|%s|%s|%s|%s\n' "$i" "$head" "$om" "$br" "${behind:-0}" "${ahead:-0}" "${inp% }"
}
'''


def _code_checkout_decls(ssot_path: Path, host: str) -> list[dict]:
    """code_checkouts declarations for one host, path-filtered."""
    try:
        ssot = yaml.safe_load(ssot_path.read_text()) or {}
    except Exception:
        return []
    decls = ((ssot.get("hosts", {}) or {}).get(host, {}) or {}) \
        .get("code_checkouts") or []
    out = []
    for d in decls:
        p = str((d or {}).get("path") or "").strip()
        if not p:
            continue
        out.append({
            "path": p,
            "ref": str(d.get("ref") or "origin/master"),
            "role": str(d.get("role") or "code"),
            "behind_max": d.get("behind_max"),
            "ahead_max": d.get("ahead_max"),
        })
    return out


def _remote_checkout_path(path: str) -> str:
    """Expand a leading ~ to $HOME so the REMOTE shell resolves it."""
    if path == "~":
        return "$HOME"
    if path.startswith("~/"):
        return "$HOME/" + path[2:]
    return path


def _probe_code_checkouts(host: str, observed: dict, ssh: bool | None,
                          ssot_path: Path) -> None:
    """Populate observed['code_checkouts'] — one extra ssh/local pass
    over the host's declared code_checkouts (card
    checkout-divergence-alarm-wiring, OPS-0084): services execute code
    straight from these trees, so checkout staleness IS service-code
    staleness. Best-effort: a failed probe lands as per-entry obs,
    never crashes the audit."""
    decls = _code_checkout_decls(ssot_path, host)
    if not decls or observed.get("unreachable"):
        return
    if ssh is None:
        ssh = not _is_local(host)
    script = [_CODE_CHECKOUT_SCRIPT]
    for i, d in enumerate(decls):
        script.append(
            f'probe {i} "{_remote_checkout_path(d["path"])}" "{d["ref"]}"')
    cmd = "\n".join(script)
    out, _err, rc = (run_ssh(host, cmd, timeout=180) if ssh
                     else run_local(cmd, timeout=180))
    obs = [None] * len(decls)
    for line in (out or "").splitlines():
        if not line.startswith("CO|"):
            continue
        f = line.split("|")
        f += [""] * (9 - len(f))
        try:
            idx = int(f[1])
        except (ValueError, IndexError):
            continue
        if not (0 <= idx < len(decls)):
            continue
        d = decls[idx]
        obs[idx] = {
            "path": d["path"], "role": d["role"], "ref": d["ref"],
            "status": f[2] or "unprobed",
            "exists": f[2] not in ("", "missing"),
            "head": f[3] or None,
            "origin_ref": f[4] or None,
            "branch": f[5] or "",
            "behind": int(f[6]) if f[6].isdigit() else None,
            "ahead": int(f[7]) if f[7].isdigit() else None,
            "in_progress": f[8].strip() or None,
            "probe_rc": rc,
        }
    for i, d in enumerate(decls):
        if obs[i] is None:
            obs[i] = {"path": d["path"], "role": d["role"],
                      "ref": d["ref"], "status": "unprobed",
                      "exists": False, "probe_rc": rc}
    observed["code_checkouts"] = obs


def audit_host(host: str, ssh: bool | None = None) -> dict:
    if ssh is None:
        ssh = not _is_local(host)

    cfg = HOSTS.get(host)
    if not cfg:
        raise SystemExit(f"Unknown host: {host}. Known: {', '.join(HOSTS)}")

    timestamp = datetime.datetime.now().astimezone().isoformat()

    if cfg["os"] == "linux":
        observed = linux_services(host, ssh)
        primary = ("active_user_services", "memory", "uptime")
    else:
        observed = macos_services(host, ssh)
        primary = ("active_services", "vm_stat", "uptime")
    # An SSH probe that returns nothing at all means the host is unreachable —
    # an empty snapshot must not read as "clean".
    observed["unreachable"] = bool(ssh) and not any(
        observed.get(k) for k in primary)

    return {
        "host": host,
        "tailscale_ip": _tailscale_ip(host),
        "timestamp": timestamp,
        "ssh_used": ssh,
        **observed,
    }


def _tailscale_ip(host: str) -> str | None:
    cfg = HOSTS[host]
    try:
        return subprocess.run(
            ["tailscale", "ip", "-4", cfg["tailnet"]],
            capture_output=True, text=True, timeout=10, check=True,
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def _is_present(expected: str, kind: str, active: set[str]) -> bool:
    if expected in active:
        return True
    for unit in active:
        # launchd units are domain-qualified (system/<label>,
        # gui/<uid>/<label>) — a bare expected label matches any domain.
        if unit.endswith("/" + expected):
            return True
        if kind == "scope":
            if unit.startswith(expected + "-") and unit.endswith(".scope"):
                return True
    return False


def diff_against_ssot(host: str, observed: dict, ssot_path: Path) -> list[str]:
    if not ssot_path.exists():
        return [f"SSOT not found at {ssot_path}"]
    try:
        ssot = yaml.safe_load(ssot_path.read_text())
    except Exception as e:
        return [f"Failed to load SSOT: {e}"]
    ssot = _merge_job_expectations(ssot)

    host_ssot = ssot.get("hosts", {}).get(host, {})
    if host_ssot.get("retired"):
        return []   # out of the placement contract entirely
    if observed.get("unreachable"):
        if host_ssot.get("offline_ok"):
            return []
        return ["host unreachable via ssh — empty snapshot "
                "(mark offline_ok/retired in ssot.audit.hosts.yml if intended)"]
    expected = host_ssot.get("expected_services", [])
    known_failed = {f["name"] for f in host_ssot.get("known_failed", [])}
    deltas = []

    if cfg := host_ssot.get("expected_resources"):
        mem = observed.get("memory", {})
        if "available" in mem:
            avail = mem["available"]
        else:
            avail = mem.get("free")
        if avail and isinstance(avail, str):
            # Very rough extraction for '913Mi'
            m = re.match(r"([0-9.]+)\s*(\w+)", str(avail))
            if m:
                mb = float(m.group(1))
                unit = m.group(2).lower()
                if unit == "gi":
                    mb *= 1024
                if cfg.get("min_free_ram_mb") and mb < cfg["min_free_ram_mb"]:
                    deltas.append(f"free RAM {avail} below threshold {cfg['min_free_ram_mb']} MiB")

    # Boot target / display-manager contract — declared per host via
    # expected_boot_target / expected_display_manager (graphical.target +
    # active DM on seat hosts, multi-user.target + inactive on declared-
    # headless VPS). Undeclared = unchecked (macOS/HAOS have no systemctl).
    # Keep delta strings in sync with service-audit-deltas.j2.
    want_target = host_ssot.get("expected_boot_target")
    if want_target:
        got_target = (observed.get("boot_target") or "").strip()
        if got_target != want_target:
            deltas.append(
                f"boot target drift: expected {want_target}, "
                f"observed {got_target or 'unknown'}")
    want_dm = host_ssot.get("expected_display_manager")
    if want_dm:
        got_dm = (observed.get("display_manager") or "unknown").strip()
        if got_dm != want_dm:
            deltas.append(
                f"display-manager.service expected {want_dm}, "
                f"observed {got_dm}")

    # `present` = unit listed in any state (failed counts — the failed-unit
    # loop reports it separately). `running` = ACTIVE column is "active".
    active_user_units = {s["unit"] for s in observed.get("active_user_services", []) if "unit" in s}
    active_system_units = {s["unit"] for s in observed.get("active_system_services", []) if "unit" in s}
    running_user = {s["unit"] for s in observed.get("active_user_services", [])
                    if s.get("state") == "active" and "unit" in s}
    running_sys = {s["unit"] for s in observed.get("active_system_services", [])
                   if s.get("state") == "active" and "unit" in s}
    # Critical timers declared on OTHER hosts: a running copy here that this
    # host does not declare is placement drift (the gap that let the two
    # timeline timers run undeclared on omen). Host-local plumbing timers
    # and ordinary undeclared timers are intentionally out of scope.
    foreign_critical_timers = {
        e["name"]
        for other, cfg in ssot.get("hosts", {}).items()
        if other != host
        for e in (cfg.get("expected_services") or [])
        if e.get("critical") and (e.get("type") == "timer" or
                                  str(e.get("name", "")).endswith(".timer"))
    }
    expected_names = set()
    for exp in expected:
        exp_name = exp["name"]
        expected_names.add(exp_name)
        exp_type = exp.get("type", "service")
        scope = exp.get("scope", "user")
        present_in = active_system_units if scope == "system" else active_user_units
        running_in = running_sys if scope == "system" else running_user
        want = exp.get("expected_state") or "active"
        if exp_type == "oneshot" and want == "active" and \
                ("unit_files_system" if scope == "system"
                 else "unit_files_user") in observed:
            # Timer/manual-triggered oneshots are legitimately inactive
            # (often unloaded) between fires — the contract is that the
            # unit file exists and isn't masked, not that it's running.
            # Probe absent (e.g. macOS observed shape) -> legacy path.
            unit_files = observed[
                "unit_files_system" if scope == "system"
                else "unit_files_user"]
            if exp_name in unit_files and \
                    not unit_files[exp_name].startswith("masked"):
                continue
            if exp_name in known_failed or \
                    exp.get("note", "").startswith("Currently disabled"):
                continue
            deltas.append(f"Expected oneshot unit missing: {exp_name}")
            continue
        present = _is_present(exp_name, exp_type, present_in)
        running = _is_present(exp_name, exp_type, running_in)
        if running and want in ("inactive", "absent"):
            deltas.append(f"Declared-{want} service is running: {exp_name}")
            continue
        if present:
            continue
        if want in ("inactive", "absent"):
            continue
        if exp_name in known_failed:
            continue
        if exp.get("note", "").startswith("Currently disabled"):
            continue
        if exp_name in observed.get("failed_user_services", []) or \
                exp_name in observed.get("failed_system_services", []):
            continue   # failed-units loop reports it — don't double-delta
        deltas.append(f"Expected service missing: {exp_name}")

    absent_names = set()
    for a in host_ssot.get("expected_absent", []):
        name = a["name"] if isinstance(a, dict) else a
        scope = a.get("scope", "user") if isinstance(a, dict) else "user"
        absent_names.add(name)
        if name in expected_names:
            continue   # expected_state:absent on the service entry already covers it
        running = running_sys if scope == "system" else running_user
        present_units = (active_system_units if scope == "system"
                         else active_user_units)
        # domain-qualified launchd units match by label suffix
        hit_running = name in running or any(
            u.endswith("/" + name) for u in running)
        hit_present = name in present_units or any(
            u.endswith("/" + name) for u in present_units)
        if hit_running:
            note = a.get("note", "") if isinstance(a, dict) else ""
            deltas.append(f"Declared-absent service still running: {name}"
                          + (f" — {note}" if note else ""))
        elif hit_present:
            deltas.append(f"Declared-absent unit tried to start (failed): {name}")

    allow = [a if isinstance(a, str) else a.get("name", "")
             for a in host_ssot.get("allowed_running", [])]
    def allowed(unit):
        return any(fnmatch.fnmatch(unit, p) for p in allow)

    is_macos = "launchd_services" in observed
    if is_macos:
        # launchd inventory — every non-noise job must be declared in
        # expected_services / expected_absent / allowed_running. This is
        # the check that would have caught adanest's ollama (OPS-1018).
        for svc in observed.get("launchd_services", []):
            unit = svc.get("unit", "")
            label = unit.rsplit("/", 1)[-1]
            if not unit or MACOS_LAUNCHD_NOISE.match(label):
                continue
            if label in expected_names or unit in expected_names or \
                    label in absent_names or unit in absent_names or \
                    allowed(label) or allowed(unit):
                continue
            deltas.append(f"Unexpected launchd service: {unit} "
                          f"(state={svc.get('state', '?')}, "
                          f"source={svc.get('source', '?')}) — declare in "
                          "expected_services, whitelist in "
                          "allowed_running, or unload it")
        # undeclared fleet processes — the ps safety net for anything
        # running outside launchd's sight (nohup, manual, other users).
        proc_globs = [p for p in host_ssot.get("allowed_processes", [])]
        for exp in expected:
            proc_globs += exp.get("procs") or []
        for p in observed.get("fleet_processes", []):
            cmd = p.get("command", "")
            if any(fnmatch.fnmatch(cmd, g) for g in proc_globs):
                continue
            if any(n and n in cmd for n in expected_names):
                continue
            deltas.append(f"Undeclared fleet process: {p.get('user', '?')} "
                          f"pid={p.get('pid', '?')} {cmd[:140]} — declare "
                          "in expected_services procs / allowed_processes")
    else:
        for s in observed.get("active_user_services", []):
            unit, state = s.get("unit"), s.get("state")
            if not unit or state != "active":
                continue
            if unit in expected_names or unit in absent_names or allowed(unit):
                continue
            if unit.endswith(".timer"):
                if OS_TIMER_RE.match(unit) or HASH_UNIT_RE.match(unit):
                    continue
                msg = (f"Unexpected running user timer: {unit} "
                       "(declare in expected_services, whitelist in "
                       "allowed_running, or stop it)")
                if unit in foreign_critical_timers:
                    msg += " (critical on another host — declare here or retire)"
                deltas.append(msg)
                continue
            if not unit.endswith(".service") or USER_SESSION_NOISE.match(unit) \
                    or HASH_UNIT_RE.match(unit):
                continue
            deltas.append(f"Unexpected running user service: {unit} "
                          "(declare in expected_services, whitelist in "
                          "allowed_running, or stop it)")
        for s in observed.get("active_system_services", []):
            unit, state = s.get("unit"), s.get("state")
            if not unit or state != "active":
                continue
            if unit in expected_names or unit in absent_names or allowed(unit):
                continue
            if unit.endswith(".timer"):
                if OS_TIMER_RE.match(unit) or HASH_UNIT_RE.match(unit):
                    continue
                msg = (f"Unexpected fleet-looking system timer: {unit} "
                       "(declare in expected_services, whitelist in "
                       "allowed_running, or stop it)")
                if unit in foreign_critical_timers:
                    msg += " (critical on another host — declare here or retire)"
                deltas.append(msg)
                continue
            if not unit.endswith(".service") or HASH_UNIT_RE.match(unit):
                continue
            if FLEET_SYS_RE.search(unit):
                deltas.append(f"Unexpected fleet-looking system service: {unit}")

    uf_user = observed.get("unit_files_user") or {}
    uf_system = observed.get("unit_files_system") or {}
    for fail in observed.get("failed_user_services", []):
        # Transient hash units and deliberately masked units (unless the
        # host SSOT still declares them) are not drift — mirror the ansible
        # service-audit-deltas.j2 failed-units filters.
        masked = str(uf_user.get(fail, "")).startswith("masked")
        if fail not in known_failed and not fail.startswith("session-") \
                and not FAILED_NOISE.match(fail) and not HASH_UNIT_RE.match(fail) \
                and not (masked and fail not in expected_names):
            deltas.append(f"Unexpected failed user service: {fail}")
    for fail in observed.get("failed_system_services", []):
        masked = str(uf_system.get(fail, "")).startswith("masked")
        if fail not in known_failed and not FAILED_NOISE.match(fail) \
                and not HASH_UNIT_RE.match(fail) \
                and not (masked and fail not in expected_names):
            deltas.append(f"Unexpected failed system service: {fail}")

    oom = observed.get("oom_kills_24h") or {}
    oom_user_n, oom_sys_n = oom.get("user") or 0, oom.get("system") or 0
    oom_total = oom_user_n + oom_sys_n
    oom_tolerance = int(host_ssot.get("oom_kills_tolerance") or 0)
    if oom_total > oom_tolerance:
        deltas.append(
            f"OOM kills in last 24h: {oom_total} "
            f"(user={oom_user_n}, system={oom_sys_n}, tolerance={oom_tolerance})"
        )

    # local-bin drift guard (card local-bin-census-...-68ebd7, phase 3):
    # a ~/.local/bin script referenced by a declared unit/job but absent
    # from ansible/files, not repo-synced and not tool-installed is an
    # unmanaged straggler — the OPS-1788 class this census exists to kill.
    if HOSTS.get(host, {}).get("os") == "linux" and \
            observed.get("local_bin"):
        deltas.extend(_local_bin_drift(
            host, observed["local_bin"],
            observed.get("local_bin_unit_refs") or {},
            expected_names))

    # Launcher integrity (card
    # audit-dangling-desktop-launcher-paths): dangling ~/.local/bin
    # symlinks and .desktop Exec targets that don't resolve are SILENT
    # no-ops on click — no unit fails, no log line, nothing in the
    # service diff. The Chrome icon sat dead ~3 weeks this way
    # (2026-12-22 incident) before anyone noticed.
    li = observed.get("launcher_integrity") or {}
    for l in li.get("dangling_links", []):
        deltas.append(
            f"Dangling ~/.local/bin symlink: {l['name']} -> "
            f"{l['target']} — running it is a silent no-op; repoint "
            "the link or remove it")
    for e in li.get("desktop_exec", []):
        if e.get("status") == "missing":
            deltas.append(
                f"Desktop launcher Exec target missing: {e['file']} "
                f"Exec={e['exec']} — menu click is a silent no-op")
        elif e.get("fragile"):
            deltas.append(
                f"Desktop Exec points into mutable checkout: "
                f"{e['file']} Exec={e['exec']} (under "
                "~/CascadeProjects — retarget to a stable path before "
                "the checkout moves or is retired)")
    if li.get("python_missing"):
        deltas.append("launcher-integrity probe skipped: remote "
                      "python3 not found — symlink/desktop checks blind")

    # code-checkout freshness (card checkout-divergence-alarm-wiring,
    # OPS-0084): expected services execute code straight from these
    # checkouts — a stale/diverged tree means the RUNNING code is not
    # origin/master (board-api served pre-OPS-2612 code ~2 days while
    # the served checkout sat 258 behind / 1936 ahead).
    deltas.extend(_code_checkout_deltas(host_ssot, observed))

    return deltas


def _code_checkout_deltas(host_ssot: dict, observed: dict) -> list[str]:
    decls = {(d.get("path") or ""): d
             for d in (host_ssot.get("code_checkouts") or [])}
    deltas = []
    for co in observed.get("code_checkouts") or []:
        decl = decls.get(co.get("path") or "", {})
        path = co.get("path") or "?"
        role = co.get("role") or decl.get("role") or "code"
        ref = co.get("ref") or "origin/master"
        label = f"{path} ({role})"
        status = co.get("status") or "unprobed"
        if status == "missing":
            deltas.append(
                f"Declared code checkout missing: {label} — the tree "
                "services execute from is gone")
            continue
        if status == "unprobed" or co.get("exists") is False:
            deltas.append(
                f"Declared code checkout unprobed: {label} "
                f"(status={status}) — service-code freshness is blind "
                "here; verify the path and ssh reachability")
            continue
        if status == "noref":
            deltas.append(
                f"Code checkout has no {ref}: {label} — fetch/upstream "
                "broken or repo moved")
            continue
        if co.get("in_progress"):
            deltas.append(
                f"Code checkout mid-operation: {label} "
                f"({co['in_progress']}) — a pull/rebase is in progress; "
                "verify it completes")
            continue
        behind = co.get("behind")
        ahead = co.get("ahead")
        if behind is None or ahead is None:
            deltas.append(
                f"Code checkout metrics unreadable: {label} "
                f"(behind={behind} ahead={ahead})")
            continue
        bmax = int(decl.get("behind_max")
                   if decl.get("behind_max") is not None
                   else host_ssot.get("code_behind_max", 50))
        amax = int(decl.get("ahead_max")
                   if decl.get("ahead_max") is not None
                   else host_ssot.get("code_ahead_max", 50))
        branch = co.get("branch") or ""
        if branch and branch != "master" and ref.endswith("/master"):
            deltas.append(
                f"Code checkout on unexpected branch: {label} on "
                f"'{branch}' (expected master)")
        if ahead > 0 and behind > 0:
            deltas.append(
                f"Code checkout diverged: {label} {behind} behind / "
                f"{ahead} ahead of {ref} — running code matches neither "
                "side (OPS-0084 split-brain signature)")
        elif behind > bmax:
            deltas.append(
                f"Code checkout stale: {label} {behind} behind {ref} "
                f"(max {bmax}) — services execute pre-merge code")
        elif ahead > amax:
            deltas.append(
                f"Code checkout unpushed: {label} {ahead} ahead of "
                f"{ref} (max {amax}) — local commits not reaching "
                "origin (push/split-brain signature)")
    return deltas


_LOCAL_BIN_MOD = None


def _local_bin_report_mod():
    """Lazy import of scripts/ops/local-bin-census-report.py (dash-named
    -> importlib, same pattern as _render_jobs_mod). Owns the
    managed_by/referenced_by classification so audit and the weekly
    census agree on what 'unmanaged' means."""
    global _LOCAL_BIN_MOD
    if _LOCAL_BIN_MOD is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "local_bin_census_report",
            REPO_ROOT / "scripts" / "ops" / "local-bin-census-report.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["local_bin_census_report"] = mod
        spec.loader.exec_module(mod)
        _LOCAL_BIN_MOD = mod
    return _LOCAL_BIN_MOD


_LOCAL_BIN_CTX = None


def _local_bin_ctx():
    """Shared RepoContext — the repo indexes are built once per audit
    run, not once per host."""
    global _LOCAL_BIN_CTX
    if _LOCAL_BIN_CTX is None:
        _LOCAL_BIN_CTX = _local_bin_report_mod().RepoContext(REPO_ROOT)
    return _LOCAL_BIN_CTX


def _local_bin_drift(host: str, local_bin: dict, unit_refs: dict,
                     declared_units: set) -> list[str]:
    try:
        lbr = _local_bin_report_mod()
        ctx = _local_bin_ctx()
    except Exception as e:
        return [f"local-bin drift check skipped ({e})"]
    out = []
    for name, e in sorted(local_bin.items()):
        entry = {"name": name, "type": e.get("type") or "file",
                 "size": e.get("size"), "mtime": None, "mode": None,
                 "sha256": e.get("sha256"),
                 "link_target": e.get("link_target"),
                 "shebang": e.get("shebang")}
        refs = lbr.referenced_by(ctx, host, name)
        # Live unit evidence: on-disk unit files naming this script,
        # intersected with the host's declared expected_services. Covers
        # declared user units that have no ssot.jobs/services ExecStart
        # trail (e.g. sidecar-collector.service).
        live_declared = sorted(
            u for u in (unit_refs.get(name) or []) if u in declared_units)
        refs = refs + [f"unit:{u}" for u in live_declared]
        if not refs:
            continue
        try:
            managed = lbr.classify(ctx, host, dict(entry))["managed_by"]
        except Exception:
            managed = "host-local"
        if managed == "host-local":
            out.append(
                f"Unmanaged local-bin script referenced by declared "
                f"unit: ~/.local/bin/{name} ({', '.join(refs[:3])}) — "
                "not in ansible/files, not repo-synced, not "
                "tool-installed; codify into ansible/files/<host>/"
                "local-bin/ + *-base.yml deploy or document the owner")
    return out


# ---------------------------------------------------------- kanban cards
# audit-auto-<host> lifecycle mirrors scripts/board/runner-fleet-health.py:
# deltas -> review card, clean -> auto-close, >=12h open -> priority bump,
# retired/offline_ok hosts never get cards. Only enabled via --cards (the
# chaba-system-report chain on tony-dell); ad-hoc runs never touch cards.

CARDS_DIR = Path(os.environ.get(
    "CHABA_AUDIT_CARDS_DIR",
    str(REPO_ROOT / "docs" / "ssot" / "kanban" / "cards")))


def _audit_card_path(host: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in host)
    return CARDS_DIR / f"audit-auto-{safe}.yml"


def _load_card(path: Path) -> dict:
    try:
        return yaml.safe_load(path.read_text()) or {}
    except Exception:
        return {}


def emit_audit_card(host: str, deltas: list, host_ssot: dict) -> str:
    """Upsert/close audit-auto-<host> from today's deltas."""
    path = _audit_card_path(host)
    today = time.strftime("%Y-%m-%d")
    if not deltas:
        card = _load_card(path)
        if path.exists() and card.get("column") == "review" and \
                card.get("generated") == "audit-hosts":
            card["column"] = "done"
            card["note"] = f"Auto-recovered {today}: audit clean."
            card["updated"] = today
            card_io.atomic_dump_card(path, card)
            return "closed"
        return "clean"
    card = _load_card(path)
    opened = card.get("updated") if card.get("column") == "review" else today
    try:
        age_h = (time.time() - time.mktime(
            time.strptime(str(opened), "%Y-%m-%d"))) / 3600
    except (ValueError, TypeError):
        age_h = 0
    card.update({
        "id": f"audit-auto-{host}",
        "title": f"Audit drift on `{host}`: {len(deltas)} delta(s) "
                 "vs expected state",
        "brief": ("Daily audit-hosts diff found service/placement drift "
                  "on this host. Deltas become work: fix the drift, or "
                  "fix the SSOT declaration (expected_services, "
                  "expected_absent, allowed_running, known_failed)."),
        "column": "review",
        "review_kind": "triage",
        "generated": "audit-hosts",
        "program": "chaba-ci",
        "area": "fleet-ops",
        "priority": "high" if age_h >= ESCALATE_H else "medium",
        "note": "\n".join(f"- {d}" for d in deltas)[:1400],
        "help": ("ssot: docs/ssot/infrastructure/ssot.audit.hosts.yml "
                 f"hosts.{host}. A delta means declared != observed: "
                 "either restore the expected state, or amend the SSOT so "
                 "the declaration matches intent (this file IS the "
                 "placement contract)."),
        "updated": opened,
    })
    if path.exists() and card == _load_card(path):
        return "unchanged"
    card_io.atomic_dump_card(path, card)
    return "updated"


def sweep_audit_cards(audited: set, ssot: dict) -> int:
    """Close audit-auto cards for hosts dropped from the audit fleet."""
    n = 0
    for path in CARDS_DIR.glob("audit-auto-*.yml"):
        host = path.stem.removeprefix("audit-auto-")
        if host in audited:
            continue
        card = _load_card(path)
        if card.get("column") == "review" and \
                card.get("generated") == "audit-hosts":
            card["column"] = "done"
            card["note"] = ("Auto-closed: host left the audit fleet "
                            "(retired or removed from ssot.audit.hosts.yml).")
            card["updated"] = time.strftime("%Y-%m-%d")
            card_io.atomic_dump_card(path, card)
            n += 1
    return n


def audited_hosts(ssot_path: Path) -> list:
    """Hosts to audit: SSOT `hosts:` entries minus retired ones."""
    try:
        ssot = yaml.safe_load(ssot_path.read_text()) or {}
    except Exception:
        return [h for h in HOSTS if h != "idc01"]
    out = []
    for h in HOSTS:
        hs = ssot.get("hosts", {}).get(h)
        if hs is None:  # not declared in audit SSOT — skip
            continue
        if hs.get("retired"):
            continue
        out.append(h)
    return out


def consolidate(output_dir: Path) -> int:
    """Fleet L2 rollup: resolve audit-hosts/* + health-monitor node state,
    render reports/fleet/FLEET-REPORT.md, write meta + timeline event."""
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    from lib.report import (append_timeline, latest_artifact, now_iso,
                            registry_nodes, resolve_all, write_meta)

    nodes = registry_nodes()
    children = [n for n in nodes
                if str(n.get("id", "")).startswith("audit-hosts/")
                or n.get("id") == "health-monitor"]
    states = resolve_all(children)

    fleet_dir = REPO_ROOT / "reports" / "fleet"
    fleet_dir.mkdir(parents=True, exist_ok=True)

    # Pull headline resources from each host's newest snapshot artifact.
    rows = []
    attention = []
    for s in states:
        host = s["id"].split("/", 1)[-1]
        res = {}
        art = latest_artifact(output_dir, f"{host}-*.yml") \
            if s["id"].startswith("audit-hosts/") else None
        if art:
            try:
                snap = yaml.safe_load(art.read_text()) or {}
                mem = snap.get("memory") or {}
                res = {
                    "ram_avail": mem.get("available") or mem.get("free") or "-",
                    "disk_pct": (snap.get("disk") or {}).get("percent", "-"),
                    "load1": (snap.get("load") or {}).get("1m", "-"),
                    "uptime": snap.get("uptime", "-"),
                }
            except Exception:
                pass
        deltas = []
        meta_path = s.get("meta_path")
        if meta_path:
            try:
                meta = yaml.safe_load(Path(meta_path).read_text()) or {}
                deltas = (meta.get("extra") or {}).get("deltas") or []
            except Exception:
                pass
        rows.append({"state": s, "res": res, "n_deltas": len(deltas)})
        if s["status"] in ("delta", "stale", "missing", "error", "unreachable"):
            attention.append(f"{s['id']}={s['status']}")
        for d in deltas:
            attention.append(f"{host}: {d}")

    status = "delta" if attention else "ok"
    bad = [f"{s['id']}={s['status']}" for s in states
           if s["status"] in ("delta", "stale", "missing", "error", "unreachable")]
    summary = f"{len(states)} nodes; " + (", ".join(bad) or "all clean")

    def fmt_ts(iso):
        if not iso:
            return "-"
        try:
            return datetime.datetime.fromisoformat(
                str(iso)).astimezone().strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return str(iso)[:16]

    md = [
        "# Fleet Report",
        "",
        f"- Generated: {now_iso()} by `scripts/audit-hosts.py --consolidate`",
        f"- Status: **{status}** — {summary}",
        "",
        "| Node | Status | Last run | Deltas | RAM avail | Disk % | Load 1m | Uptime |",
        "|------|--------|----------|--------|-----------|--------|---------|--------|",
        *[f"| `{r['state']['id']}` | {r['state']['status']} | "
          f"{fmt_ts(r['state']['last_run'])} | {r['n_deltas']} | "
          f"{r['res'].get('ram_avail', '-')} | {r['res'].get('disk_pct', '-')} | "
          f"{r['res'].get('load1', '-')} | {r['res'].get('uptime', '-')} |"
          for r in rows],
        "",
    ]
    if attention:
        md += ["## Attention", "",
               *[f"- {a}" for a in attention], ""]
    md += ["_Generated file — do not hand-edit._", ""]
    report_path = fleet_dir / "FLEET-REPORT.md"
    report_path.write_text("\n".join(md), encoding="utf-8")

    write_meta(
        fleet_dir / "meta.yml",
        node="fleet",
        layer="L2-domain",
        purpose="Cross-host rollup — delta trend + resource min/max over window",
        generated_by="scripts/audit-hosts.py --consolidate",
        status=status,
        summary=summary,
        sources=[r["state"]["meta_path"] or "" for r in rows],
        children=[s["id"] for s in states],
        extra={"attention": attention},
    )
    append_timeline("fleet", "L2", status, summary, ref=report_path)
    print(f"Wrote {report_path}")
    print(f"Status: {status} — {summary}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Snapshot a host's service and resource state")
    parser.add_argument("--host", choices=list(HOSTS))
    parser.add_argument("--all", action="store_true",
                        help="Audit every non-retired host declared in the SSOT")
    parser.add_argument("--consolidate", action="store_true",
                        help="Render the fleet L2 rollup instead of auditing a host")
    parser.add_argument("--cards", action="store_true",
                        help="Upsert/close audit-auto-<host> kanban cards "
                             "(served-checkout runs only — tony-dell chain)")
    parser.add_argument("--ssot", type=Path, default=SSOT_DEFAULT)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR_DEFAULT)
    parser.add_argument("--ssh", action="store_true", default=None,
                        help="Force ssh even when running on the target host")
    parser.add_argument("--no-ssh", action="store_true", help="Force local execution")
    parser.add_argument("--save-to-ssot", action="store_true",
                        help="Write the observed live state back into the SSOT")
    args = parser.parse_args()

    if args.consolidate:
        raise SystemExit(consolidate(args.output_dir))
    if args.all:
        rc = 0
        for h in audited_hosts(args.ssot):
            try:
                rc |= run_one(h, args)
            except Exception as e:
                print(f"audit {h} crashed: {e}")
                rc = 1
        if args.cards:
            n = sweep_audit_cards(set(audited_hosts(args.ssot)), None)
            if n:
                print(f"swept {n} stale audit-auto card(s)")
        raise SystemExit(rc)
    if not args.host:
        parser.error("--host or --all is required unless --consolidate is given")
    raise SystemExit(run_one(args.host, args))


def run_one(host: str, args) -> int:
    ssh = None
    if args.ssh:
        ssh = True
    elif args.no_ssh:
        ssh = False

    observed = audit_host(host, ssh)
    _probe_code_checkouts(host, observed, ssh, args.ssot)
    deltas = diff_against_ssot(host, observed, args.ssot)
    observed["deltas"] = deltas

    if args.save_to_ssot:
        save_to_ssot(host, observed, args.ssot)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    report_path = args.output_dir / f"{host}-{ts}.yml"
    report_path.write_text(yaml.safe_dump(observed, sort_keys=False, allow_unicode=True))
    emit_meta(host, observed, deltas, report_path, args.output_dir)

    if args.cards:
        try:
            ssot = yaml.safe_load(args.ssot.read_text()) or {}
            host_ssot = ssot.get("hosts", {}).get(host, {})
            rc = emit_audit_card(host, deltas, host_ssot)
            print(f"audit-auto-{host}: {rc}")
        except Exception as e:
            print(f"audit-auto-{host}: card emit failed: {e}")

    print(f"Wrote report: {report_path}")
    print(f"Tailscale IP: {observed.get('tailscale_ip')}")
    if observed.get("unreachable"):
        print("Host unreachable — snapshot is empty (ssh failed)")
    if deltas:
        print("Deltas:")
        for d in deltas:
            print(f"  - {d}")
    else:
        print("No deltas against SSOT expected state.")
    return 0


def emit_meta(host: str, observed: dict, deltas: list[str],
              report_path: Path, output_dir: Path):
    """Write the node's meta.yml + timeline event (ssot.reports.yml L1)."""
    try:
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        from lib.report import append_timeline, write_meta
    except Exception as e:
        print(f"meta emit skipped (lib.report unavailable): {e}")
        return
    if observed.get("unreachable"):
        # target-side condition, not a producer crash — nodes with
        # offline_ok tolerate it (laptops sleep), others flag as sustained
        status, summary = "unreachable", "unreachable — empty snapshot (ssh failed)"
    else:
        status = "delta" if deltas else "ok"
        summary = f"{len(deltas)} delta(s)" if deltas else "clean"
    try:
        write_meta(
            output_dir / f"meta.{host}.yml",
            node=f"audit-hosts/{host}",
            layer="L1-producer",
            purpose="Host snapshot + delta vs expected services/resources",
            generated_by=f"scripts/audit-hosts.py --host {host}",
            status=status,
            summary=summary,
            sources=[report_path.name],
            extra={
                "deltas": deltas,
                "tailscale_ip": observed.get("tailscale_ip"),
                "ssh_used": observed.get("ssh_used"),
            },
        )
        append_timeline(f"audit-hosts/{host}", "L1", status, summary,
                        ref=report_path)
    except Exception as e:
        print(f"meta/timeline emit failed (report still written): {e}")


def save_to_ssot(host: str, observed: dict, ssot_path: Path):
    if not ssot_path.exists():
        print(f"SSOT not found at {ssot_path}; skipping --save-to-ssot")
        return
    ssot = yaml.safe_load(ssot_path.read_text())
    if "hosts" not in ssot or host not in ssot.get("hosts", {}):
        print(f"Host {host} not found in SSOT; skipping --save-to-ssot")
        return

    disk = observed.get("disk", {})
    if "size" in disk and "total" not in disk:
        disk["total"] = disk["size"]

    ssot["hosts"][host]["last_observed"] = {
        "observed_at": observed.get("timestamp"),
        "active_user_services": [
            s["unit"] for s in observed.get("active_user_services", []) if "unit" in s
        ],
        "active_system_services": [
            s["unit"] for s in observed.get("active_system_services", []) if "unit" in s
        ],
        "failed_user_services": observed.get("failed_user_services", []),
        "failed_system_services": observed.get("failed_system_services", []),
        "oom_kills_24h": observed.get("oom_kills_24h", {}),
        "boot_target": observed.get("boot_target"),
        "display_manager": observed.get("display_manager"),
        "memory": observed.get("memory", {}),
        "swap": observed.get("swap", {}),
        "disk": disk,
        "load": observed.get("load", {}),
        "uptime": observed.get("uptime", ""),
        "top_processes": observed.get("top_processes", []),
        "notes": [f"Live snapshot from audit-hosts.py at {observed.get('timestamp', '?')}"],
    }
    ssot_path.write_text(yaml.safe_dump(ssot, sort_keys=False, allow_unicode=True))
    print(f"Updated SSOT last_observed for {host}")


if __name__ == "__main__":
    main()
