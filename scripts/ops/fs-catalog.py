#!/usr/bin/env python3
"""fs-catalog.py — read-only per-host filesystem catalog (phase 2).

Sibling of home-catalog.py (card fs-catalog-phase-2-system-dirs-var-opt-
e-0ca2c0, Tony request 2026-12-05). Where home-catalog covers ~ at
depth-2, this covers the rest of the disk surface:

  depth1   immediate children of each system root
           (/etc /var /opt /srv /usr/local /root) and of every
           /home/<user> — one `du -x -B1 -dN` pass per root.
  depth2   children of /var/{lib,log,cache,tmp} (from a single
           `du -d2 /var`) and grandchildren of /opt (`du -d2 /opt`).
  whales   depth-3 breakdown of the known-big config/cache dirs per
           home user: ~/.config/{containers,systemd,secrets,
           dell-lane-configs,mn-ha-dev} in full and ~/.cache top-10 —
           harvested from the same `du -d3 <home>` pass, NOT extra
           traversals and NOT full-depth recursion.
  age_profiles  file-count/byte histogram by age for paths in
           --age-profile (default /var/tmp — the suspicious persistent
           tmp flagged in the 2026-12-05 survey).
  filesystems   `df -B1 -PT` so week-over-week disk-% deltas surface
           (omen hit 83% before anyone noticed).

Every entry carries a `tier` guess for the phase-2 tidy pass:

  declared-data      named data tiers (backups, restic, mddb*, models,
                     media, ollama, secrets, podman/containers storage,
                     checkouts) — never-touch for tidy.
  cache              disposable caches (/var/cache, ~/.cache, browser/
                     tool caches, tmp dirs).
  app-data           app/system-managed state (snapd, apt, journal,
                     waydroid, /etc, /usr/local, /opt payloads).
  residue-candidate  tmp-ish/crash/salvage patterns tidy should review
                     (/var/tmp, kdump, .bak, moved-YYYYMMDD, trash).
  unknown            honest fallback — human review.

The controller-side fs-catalog-report.py refines `tier` against the
declared data paths in repo SSOT (ssot.storage.yml, ssot.cleanup.yml
protected_paths) — name heuristics live here, declarations live there.

Read-only: du/find/df subprocesses + lstat only; never writes. stdlib
only; designed to run under ansible (the collector task uses become so
/root and restricted /var/lib subdirs are fully counted) and stay under
the playbook's ~90 s/host budget — sizing runs in a worker pool, every subprocess is
deadline-bounded, and a blown budget degrades to missing keys rather
than a late answer. Missing paths (macOS layout, absent dirs) are
skipped, not errors.

Usage:
  fs-catalog.py [--budget 55] [--workers 8]
                [--system-roots /etc,/var,/opt,/srv,/usr/local,/root]
                [--age-profile /var/tmp]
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
from datetime import datetime

# --- tier classification (ordered; first match wins) ------------------------

RESIDUE_RES = [
    re.compile(p, re.I) for p in (
        r"(^|/)tmp$", r"(^|/)tmp/", r"\.tmp$", r"\.part$", r"\.partial$",
        r"\.bak$", r"\.old$", r"-old$", r"coredump", r"core\.\d+",
        r"(^|/)core$", r"kdump", r"crash",
        r"(^|/)trash", r"\.Trash", r"salvage", r"moved-\d{8}",
        r"\.disk\.tmp", r"\.nfs\d", r"orphan", r"\.pc$", r"\.swp$",
        r"(^|/)lost\+found$",
    )
]

CACHE_RES = [
    re.compile(p, re.I) for p in (
        r"(^|/)var/cache", r"\.cache", r"(^|[-_.])caches?([-_.]|$)",
        r"(^|/)\.npm$", r"(^|/)\.yarn$", r"(^|/)\.pnpm-store$",
        r"(^|/)\.bun$", r"(^|/)\.cargo$", r"(^|/)\.rustup$",
        r"(^|/)\.gradle$", r"(^|/)\.m2$", r"(^|/)\.nuget$",
        r"(^|/)\.venv", r"(^|/)venv$", r"(^|/)node_modules$",
        r"(^|/)__pycache__$", r"(^|/)\.pytest_cache$",
        r"(^|/)pip$", r"(^|/)uv$", r"(^|/)huggingface$",
        r"(^|/)ms-playwright", r"(^|/)puccinialin",
        r"(^|/)mozilla$", r"(^|/)chromium$", r"(^|/)google-chrome$",
        r"(^|/)firefox$", r"(^|/)brave$", r"(^|/)vivaldi$",
        r"(^|/)opera$", r"(^|/)microsoft-edge$",
    )
]

DECLARED_DATA_RES = [
    re.compile(p, re.I) for p in (
        r"mddb", r"restic", r"(^|[-_.])backups?([-_.]|$)",
        r"media-corpus", r"(^|[-_.])models?([-_.]|$)", r"\.ollama",
        r"(^|[-_.])evals?([-_.]|$)", r"takeout", r"web-srv",
        r"(^|[-_.])data([-_.]|$)", r"documents?", r"downloads?",
        r"pictures?", r"videos?", r"music?", r"(^|/)desktop$",
        r"(^|[-_.])archive([-_.]|$)", r"secrets?", r"containers?",
        r"podman", r"(^|/)srv(/|$)", r"checkouts?", r"cascadeprojects",
        r"worktrees?", r"(^|[-_.])repos?([-_.]|$)",
        r"(^|/)projects?$",
    )
]

# System-managed state that is neither cache nor declared data —
# app-data is the honest middle tier (managed, don't touch casually,
# but not a named backup path). Kept broad on purpose: unmatched
# entries fall to `unknown`, which is the review bucket.
APP_DATA_RES = [
    re.compile(p, re.I) for p in (
        # package managers / OS state
        r"snapd", r"(^|/)apt$", r"(^|/)aptitude", r"(^|/)dpkg$",
        r"(^|/)unattended-upgrades", r"(^|/)packagekit",
        r"(^|/)alternatives$", r"(^|/)ssl$", r"(^|/)ssh$",
        r"(^|/)ssl-cert", r"(^|/)ca-certificates",
        # logging / init / sessions
        r"(^|/)journal", r"(^|/)log$", r"(^|/)logs?$", r"logrotate",
        r"rsyslog", r"syslog", r"(^|/)cron", r"(^|/)anacron",
        r"(^|/)systemd$", r"(^|/)dbus", r"(^|/)polkit",
        r"(^|/)accounts", r"(^|/)cloud-init", r"(^|/)audit",
        # net + desktop plumbing (managed, not data)
        r"(^|/)NetworkManager$", r"(^|/)wpa_supplicant", r"(^|/)iwd$",
        r"(^|/)ModemManager", r"(^|/)cups", r"(^|/)avahi",
        r"(^|/)bluetooth", r"(^|/)upower", r"(^|/)udisks",
        r"(^|/)colord", r"(^|/)sane", r"(^|/)speech",
        r"(^|/)snap$", r"(^|/)flatpak", r"(^|/)appimage",
        r"(^|/)wine", r"(^|/)steam", r"(^|/)lutris",
        r"(^|/)dosbox", r"(^|/)virtualbox", r"(^|/)vmware",
        r"(^|/)qemu", r"(^|/)libvirt", r"(^|/)kvm$",
        r"(^|/)waydroid", r"(^|/)android", r"(^|/)sdk$",
        r"(^|/)ndk$", r"(^|/)platform-tools", r"(^|/)build-tools",
        # containers runtimes that are NOT declared podman/quadlet
        # storage (those match DECLARED_DATA_RES 'containers?' first)
        r"(^|/)docker", r"(^|/)containerd", r"(^|/)cri-o",
        r"(^|/)runc", r"(^|/)buildkit", r"(^|/)gvisor",
        r"(^|/)kata", r"(^|/)firecracker", r"(^|/)ignite",
        r"(^|/)buildah", r"(^|/)skopeo",
        # IaC / orchestration CLIs state
        r"(^|/)operator", r"(^|/)helm$", r"(^|/)kustomize",
        r"(^|/)kustomization", r"(^|/)jsonnet", r"(^|/)cue$",
        r"(^|/)dhall", r"(^|/)nickel", r"(^|/)pulumi",
        r"(^|/)terraform", r"(^|/)tofu", r"(^|/)ansible",
        r"(^|/)puppet", r"(^|/)chef", r"(^|/)salt$",
        r"(^|/)cfengine", r"(^|/)rudder", r"(^|/)mgmt$",
        # accounts / audit
        r"(^|/)passwd", r"(^|/)shadow", r"(^|/)group$",
        r"(^|/)gshadow", r"(^|/)subuid", r"(^|/)subgid",
        r"(^|/)login\.defs", r"(^|/)securetty", r"(^|/)faillog",
        r"(^|/)lastlog", r"(^|/)wtmp", r"(^|/)btmp", r"(^|/)utmp",
        r"(^|/)ausearch", r"(^|/)aureport", r"(^|/)autrace",
        r"(^|/)fanotify", r"(^|/)inotify",
        # editors / shells / desktop misc
        r"(^|/)vim$", r"(^|/)emacs$", r"(^|/)nano$",
        r"(^|/)bash_completion", r"(^|/)skel$", r"(^|/)rc\d",
        r"(^|/)init\.d$", r"(^|/)xdg$", r"(^|/)dconf$",
        r"(^|/)gdm", r"(^|/)gnome", r"(^|/)gtk", r"(^|/)kde",
        r"(^|/)qt", r"(^|/)ibus$", r"(^|/)fcitx", r"(^|/)xorg",
        r"(^|/)X11$", r"(^|/)wayland", r"(^|/)mesa",
        r"(^|/)vulkan", r"(^|/)dri$", r"(^|/)alsa", r"(^|/)sof",
        r"(^|/)pulseaudio", r"(^|/)pipewire", r"(^|/)wireplumber",
        r"(^|/)jack", r"(^|/)pulse$", r"(^|/)fonts$",
        r"(^|/)fontconfig$", r"(^|/)icons$", r"(^|/)themes$",
        r"(^|/)cursor", r"(^|/)wallpapers",
        # chat / mail clients (app state, not user data)
        r"(^|/)slack", r"(^|/)discord", r"(^|/)teams",
        r"(^|/)zoom$", r"(^|/)webex", r"(^|/)skype",
        r"(^|/)telegram", r"(^|/)whatsapp", r"(^|/)signal",
        r"(^|/)matrix", r"(^|/)element", r"(^|/)irc$",
        r"(^|/)weechat", r"(^|/)irssi", r"(^|/)hexchat",
        r"(^|/)thunderbird", r"(^|/)evolution", r"(^|/)geary",
        r"(^|/)mutt$", r"(^|/)neomutt", r"(^|/)alpine$",
        r"(^|/)notmuch", r"(^|/)offlineimap", r"(^|/)getmail",
        r"(^|/)fetchmail", r"(^|/)procmail", r"(^|/)maildrop",
        r"(^|/)sieve", r"(^|/)dovecot", r"(^|/)postfix",
        r"(^|/)exim", r"(^|/)sendmail", r"(^|/)opensmtpd",
        r"(^|/)dma$", r"(^|/)msmtp", r"(^|/)nullmailer",
        r"(^|/)spamassassin", r"(^|/)clamav", r"(^|/)amavis",
        r"(^|/)opendkim", r"(^|/)opendmarc", r"(^|/)dkim",
        r"(^|/)spf", r"(^|/)dmarc", r"(^|/)bimi",
        r"(^|/)mta-sts", r"(^|/)tls-rpt", r"(^|/)letsencrypt",
        r"(^|/)certbot", r"(^|/)acme", r"(^|/)dehydrated",
        r"(^|/)lego$",
        # web / proxy / msg brokers
        r"(^|/)caddy", r"(^|/)nginx", r"(^|/)apache",
        r"(^|/)httpd", r"(^|/)lighttpd", r"(^|/)haproxy",
        r"(^|/)traefik", r"(^|/)envoy", r"(^|/)istio",
        r"(^|/)linkerd", r"(^|/)consul", r"(^|/)etcd",
        r"(^|/)zookeeper", r"(^|/)kafka", r"(^|/)rabbitmq",
        r"(^|/)nats", r"(^|/)redis", r"(^|/)memcached",
        r"(^|/)varnish", r"(^|/)squid", r"(^|/)tinyproxy",
        r"(^|/)privoxy", r"(^|/)polipo", r"(^|/)shadowsocks",
        r"(^|/)v2ray", r"(^|/)xray", r"(^|/)trojan",
        r"(^|/)wireguard", r"(^|/)openvpn", r"(^|/)ipsec",
        r"(^|/)strongswan", r"(^|/)libreswan", r"(^|/)openswan",
        r"(^|/)tinc$", r"(^|/)zerotier", r"(^|/)nebula",
        r"(^|/)headscale", r"(^|/)tailscale", r"(^|/)l2tp",
        r"(^|/)pptp", r"(^|/)sstp", r"(^|/)openconnect",
        r"(^|/)ocserv", r"(^|/)anyconnect",
        r"(^|/)globalprotect", r"(^|/)forticlient", r"(^|/)pulse",
        r"(^|/)ivanti", r"(^|/)checkpoint", r"(^|/)f5$",
        r"(^|/)netscaler", r"(^|/)citrix", r"(^|/)vsphere",
        r"(^|/)esxi", r"(^|/)proxmox", r"(^|/)pve$",
        r"(^|/)xcp-ng", r"(^|/)xen$", r"(^|/)hyperv",
        r"(^|/)lxc$", r"(^|/)lxd$", r"(^|/)incus",
        r"(^|/)img$", r"(^|/)distro$", r"(^|/)manifest",
        # build toolchains
        r"(^|/)gradle", r"(^|/)maven", r"(^|/)ant$",
        r"(^|/)cmake", r"(^|/)ninja", r"(^|/)meson",
        r"(^|/)gcc$", r"(^|/)g\+\+", r"(^|/)clang",
        r"(^|/)llvm", r"(^|/)jdk", r"(^|/)jre$",
        r"(^|/)openjdk", r"(^|/)go$", r"(^|/)rust$",
        r"(^|/)cargo", r"(^|/)rustup", r"(^|/)node$",
        r"(^|/)nodejs", r"(^|/)npm$", r"(^|/)npx$",
        r"(^|/)yarn", r"(^|/)pnpm", r"(^|/)bun$",
        r"(^|/)deno", r"(^|/)python", r"(^|/)python3",
        r"(^|/)pip$", r"(^|/)pip3", r"(^|/)conda",
        r"(^|/)miniconda", r"(^|/)anaconda", r"(^|/)mamba",
        r"(^|/)julia", r"(^|/)r$", r"(^|/)R$",
        r"(^|/)matlab", r"(^|/)octave", r"(^|/)scilab",
        r"(^|/)labview", r"(^|/)simulink",
        # IDEs / AI assistants
        r"(^|/)vscode", r"(^|/)code$", r"(^|/)cursor",
        r"(^|/)windsurf", r"(^|/)devin$", r"(^|/)antigravity",
        r"(^|/)gemini", r"(^|/)copilot", r"(^|/)tabnine",
        r"(^|/)codeium",
    )
]


def tier_for(path: str, name: str, type_: str) -> str:
    """Best-effort data-tier guess for an fs entry. Unknown is honest —
    the controller refines against SSOT declarations."""
    p = path.lower()
    if type_ == "link":
        return "unknown"
    for rx in RESIDUE_RES:
        if rx.search(p):
            return "residue-candidate"
    for rx in CACHE_RES:
        if rx.search(p):
            return "cache"
    for rx in DECLARED_DATA_RES:
        if rx.search(p):
            return "declared-data"
    for rx in APP_DATA_RES:
        if rx.search(p):
            return "app-data"
    return "unknown"


# --- helpers -----------------------------------------------------------------

def entry_type(path: str, st_mode: int) -> str:
    import stat as statmod
    if statmod.S_ISDIR(st_mode):
        return "dir"
    if statmod.S_ISREG(st_mode):
        return "file"
    if statmod.S_ISLNK(st_mode):
        return "link"
    return "other"


def iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def mk_entry(path: str, size: int | None = None) -> dict:
    try:
        st = os.lstat(path)
        typ, mt = entry_type(path, st.st_mode), st.st_mtime
    except OSError:
        typ, mt = "other", None
    name = os.path.basename(path.rstrip("/")) or path
    return {
        "name": name, "path": path, "type": typ,
        "size_bytes": size, "mtime": iso(mt),
        "tier": tier_for(path, name, typ),
    }


def du_d(path: str, depth: int, timeout: float) -> list[tuple[int, str]] | None:
    """du -x -B1 -d<depth> -- path -> [(size_bytes, abspath), ...] minus
    the path's own total line. None on timeout/error/empty."""
    try:
        p = subprocess.run(
            ["du", "-x", "-B1", f"-d{depth}", "--", path],
            capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if not p.stdout.strip():
        return None
    out = []
    base = path.rstrip("/")
    for line in p.stdout.splitlines():
        parts = line.split("\t", 1)
        if len(parts) != 2:
            continue
        try:
            size = int(parts[0])
        except ValueError:
            continue
        child = parts[1]
        if child.rstrip("/") == base:
            continue  # the dir's own total line
        out.append((size, child))
    return out


def df_all(timeout: float = 10.0) -> list[dict]:
    """df -B1 -PT parsed: fs type size used avail pct mount."""
    try:
        p = subprocess.run(
            ["df", "-B1", "-PT",
             "-x", "tmpfs", "-x", "devtmpfs", "-x", "overlay",
             "-x", "squashfs", "-x", "efivarfs"],
            capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return []
    out = []
    for line in p.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 7:
            continue
        try:
            size, used, avail = (int(parts[2]), int(parts[3]),
                                 int(parts[4]))
            pct = int(parts[5].rstrip("%"))
        except ValueError:
            continue
        out.append({
            "fs": parts[0], "fstype": parts[1],
            "size_bytes": size, "used_bytes": used, "avail_bytes": avail,
            "use_pct": pct,
            "mount": " ".join(parts[6:]),
        })
    return out


def age_profile(path: str, timeout: float = 20.0) -> dict | None:
    """Age histogram for regular files under path via find -printf.
    Buckets: <1d, 1-7d, 7-30d, 30-90d, >90d. None on timeout/error."""
    try:
        p = subprocess.run(
            ["bash", "-c",
             'find -- "$1" -xdev -type f -printf \'%T@ %s\\n\' 2>/dev/null',
             "_", path],
            capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return None
    # rc!=0 with empty stdout = permission-denied dirs (unprivileged
    # run) or genuinely no regular files — report zeros + a note rather
    # than dropping the path silently. Partial stdout still aggregates.
    note = None
    if p.returncode != 0 and not p.stdout.strip():
        note = "no readable regular files (permission-denied or empty)"
    now = time.time()
    edges = [86400, 7 * 86400, 30 * 86400, 90 * 86400]
    labels = ["<1d", "1-7d", "7-30d", "30-90d", ">90d"]
    buckets = [{"label": l, "files": 0, "bytes": 0} for l in labels]
    newest = oldest = None
    total_files = 0
    for line in p.stdout.splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        try:
            ts, sz = float(parts[0]), int(parts[1])
        except ValueError:
            continue
        age = now - ts
        idx = 0
        for i, e in enumerate(edges):
            if age >= e:
                idx = i + 1
        buckets[idx]["files"] += 1
        buckets[idx]["bytes"] += sz
        total_files += 1
        newest = ts if newest is None or ts > newest else newest
        oldest = ts if oldest is None or ts < oldest else oldest
    return {
        "path": path, "files": total_files,
        "buckets": buckets, "note": note,
        "newest": iso(newest), "oldest": iso(oldest),
    }


def home_users() -> list[str]:
    """Every real home dir under /home (all users, not just $HOME)."""
    homes = []
    try:
        for name in sorted(os.listdir("/home")):
            p = f"/home/{name}"
            if os.path.isdir(p) and not os.path.islink(p):
                homes.append(p)
    except OSError:
        pass
    return homes


WHALEREL = [
    ".config/containers", ".config/systemd", ".config/secrets",
    ".config/dell-lane-configs", ".config/mn-ha-dev",
]
CACHE_TOP_N = 10
# du -d3 <home> reports descendants to depth 3: home=0, .config=1,
# containers=2, mddb-ops=3 — exactly the whale children we need.
HOME_DU_DEPTH = 3


def split_du(res: list[tuple[int, str]], root: str):
    """Split a du -dN result into (depth1_children, deeper).
    deeper = {abs_parent_path: [(size, child), ...]} for depth>=2."""
    kids, deeper = [], {}
    for size, child in res:
        rel = os.path.relpath(child, root)
        if "/" not in rel:
            kids.append((size, child))
        else:
            deeper.setdefault(os.path.dirname(child), []).append(
                (size, child))
    kids.sort(key=lambda kv: -kv[0])
    for items in deeper.values():
        items.sort(key=lambda kv: -kv[0])
    return kids, deeper


def catalog(budget: float, workers: int,
            system_roots: list[str], age_paths: list[str]) -> dict:
    t0 = time.monotonic()
    deadline = t0 + budget
    host = socket.gethostname().split(".")[0]

    roots = [r for r in system_roots if os.path.isdir(r)]
    homes = home_users()

    # jobs: (kind, path, du_depth)
    #  kind "sys"  -> depth1[root] + filtered depth2
    #  kind "home" -> depth1[home] + whales harvested from deeper map
    jobs = []
    for r in roots:
        depth = 2 if r in ("/var", "/opt") else 1
        jobs.append(("sys", r, depth))
    for h in homes:
        jobs.append(("home", h, HOME_DU_DEPTH))

    depth1: dict[str, list[dict]] = {}
    depth2: dict[str, list[dict]] = {}
    whales: dict[str, list[dict]] = {}
    var_keep = {"/var/lib", "/var/log", "/var/cache", "/var/tmp"}

    # du jobs get nearly the whole budget: homes are the whales and a
    # timed-out home means an empty catalog. Age profiles + df run in
    # the tail (age jobs are few and small; df is instant).
    du_deadline = t0 + budget - 8.0

    def du_job(job):
        kind, path, depth = job
        remain = du_deadline - time.monotonic()
        if remain <= 0.5:
            return job, None
        return job, du_d(path, depth, min(80.0, remain))

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for job, res in ex.map(du_job, jobs):
            kind, path, _depth = job
            if res is None:
                depth1[path] = []
                continue
            kids, deeper = split_du(res, path)
            depth1[path] = [mk_entry(c, s) for s, c in kids]
            if kind == "sys":
                if path == "/var":
                    for parent in sorted(var_keep):
                        items = deeper.get(parent)
                        if items:
                            depth2[parent] = [mk_entry(c, s)
                                              for s, c in items]
                elif path == "/opt":
                    # grandchildren of /opt grouped under depth2["/opt"]
                    grand = []
                    for parent, items in deeper.items():
                        if os.path.dirname(parent) == "/opt":
                            grand.extend(items)
                    if grand:
                        grand.sort(key=lambda kv: -kv[0])
                        depth2["/opt"] = [mk_entry(c, s)
                                          for s, c in grand]
            else:
                # home: harvest whale children from the deeper map
                for rel in WHALEREL:
                    wp = os.path.join(path, rel)
                    items = deeper.get(wp)
                    if items:
                        whales[wp] = [mk_entry(c, s) for s, c in items]
                cache = os.path.join(path, ".cache")
                items = deeper.get(cache)
                if items:
                    whales[cache] = [mk_entry(c, s)
                                     for s, c in items[:CACHE_TOP_N]]

    # phase B (shared deadline): age profiles.
    age_profiles: dict[str, dict] = {}
    def age_one(p):
        remain = deadline - time.monotonic()
        if remain <= 0.5:
            return p, None
        return p, age_profile(p, min(15.0, remain))

    age_jobs = [p for p in age_paths if os.path.exists(p)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for p, prof in ex.map(age_one, age_jobs):
            if prof is not None:
                age_profiles[p] = prof

    filesystems = df_all()

    elapsed = round(time.monotonic() - t0, 1)
    return {
        "host": host,
        "generated_at": iso(time.time()),
        "budget_s": budget,
        "elapsed_s": elapsed,
        "roots": roots + homes,
        "depth1": depth1,
        "depth2": depth2,
        "whales": whales,
        "age_profiles": age_profiles,
        "filesystems": filesystems,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--budget", type=float, default=55.0,
                    help="total seconds before sampling stops")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--system-roots",
                    default="/etc,/var,/opt,/srv,/usr/local,/root")
    ap.add_argument("--age-profile", default="/var/tmp",
                    help="comma-separated paths to age-profile")
    args = ap.parse_args()

    roots = [r for r in args.system_roots.split(",") if r]
    ages = [p for p in args.age_profile.split(",") if p]
    doc = catalog(args.budget, args.workers, roots, ages)
    json.dump(doc, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
