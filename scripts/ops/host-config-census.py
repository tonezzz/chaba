#!/usr/bin/env python3
"""host-config-census.py — read-only census of host-local static config.

Card host-config-drift-audit-phase3 (AUD-1874) — phase-3 coverage gap
after the catalog stack (home/fs/process/local-bin). Sibling of
local-bin-census.py: same collector -> playbook -> reports/ pattern.

Emits one JSON document on stdout covering six surfaces:

  shell_rc   ~/.bashrc ~/.zshrc ~/.profile ~/.bash_profile (+ .zprofile
             .zshenv .bash_logout .zlogout when present): size, sha256,
             mode, mtime, content, and the /etc/skel counterpart — the
             report side diffs content vs skel to flag host-local
             custom blocks. /etc/profile.d/*.sh names are listed too.
  packages   dpkg installed set (count + full name list + sha256),
             apt-mark showmanual/showauto, pipx list --short,
             pip list --user + pip list (freeze format). Report-only —
             nothing here is ever removed.
  ssh_keys   every readable authorized_keys (target user, all /home/*,
             /root): per-line {fingerprint SHA256:..., type, options,
             comment}; plus the host's own ~/.ssh/*.pub identities so the
             report side can rebuild the ssh-mesh declared-key universe
             (scripts/ops/ssh-mesh-sync.sh model: mesh hosts from
             ssot.host-capacity.yml, default pubkey per host).
  firewall   tool presence (ufw/iptables/nft/firewalld), unit
             enable/active state, `ufw status verbose`, /etc/ufw/ufw.conf
             key=val, nft list ruleset + iptables-save (line count,
             sha256, head — full text never leaves the host), tailscale
             serve/funnel status.
  cron       /var/spool/cron/crontabs/* per-user crontabs (content),
             /etc/crontab, /etc/cron.d/*, run-parts dir listings,
             /etc/anacrontab. systemd timers own fleet scheduling —
             cron entries duplicating them are report findings.
  logrotate  /etc/logrotate.conf head + every /etc/logrotate.d entry
             {name, size, sha256, content (<=400 lines)} — the report
             side greps the repo to verify each is ansible-declared.

Read-only: stat/read/hash/subprocess probes only; never writes. Every
section is independently guarded — a failed probe lands in that
section's "error" key, not a dead census. stdlib only; safe under
ansible become (root) or plain ssh (user) — pass --home/--user so the
right home is scanned either way.

Usage:
  host-config-census.py [--home DIR] [--user NAME]
"""
from __future__ import annotations

import argparse
import base64
import difflib
import glob
import hashlib
import json
import os
import pwd
import socket
import subprocess
import sys
from datetime import datetime

RC_CANDIDATES = [
    ".bashrc", ".zshrc", ".profile", ".bash_profile",
    ".zprofile", ".zshenv", ".bash_logout", ".zlogout",
]
SKEL = "/etc/skel"

FIREWALL_TOOLS = ["ufw", "iptables", "ip6tables", "nft", "firewall-cmd"]
FIREWALL_UNITS = [
    "ufw.service", "nftables.service", "firewalld.service",
    "iptables.service", "netfilter-persistent.service",
]
CRON_SPOLL_DIRS = [
    "/etc/cron.hourly", "/etc/cron.daily", "/etc/cron.weekly",
    "/etc/cron.monthly",
]
MAX_RULESET_HEAD = 80
MAX_LOGROTATE_CONTENT_LINES = 400
CMD_TIMEOUT = 25


def sh(cmd: str, timeout: int = CMD_TIMEOUT) -> tuple[str, int]:
    """Run a shell command; return (stdout, rc). Never raises."""
    try:
        p = subprocess.run(
            ["bash", "-c", cmd], capture_output=True, text=True,
            timeout=timeout)
        return p.stdout, p.returncode
    except Exception as e:  # timeout, missing bash, ...
        return f"__error__ {e}", 124


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def read_text(path: str, cap: int | None = None) -> str | None:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            data = f.read()
        if cap is not None and len(data) > cap:
            data = data[:cap] + f"\n__truncated__ ({len(data)} chars total)"
        return data
    except OSError:
        return None


def file_stat(path: str) -> dict | None:
    try:
        st = os.lstat(path)
    except OSError:
        return None
    return {
        "exists": True,
        "size": st.st_size,
        "mode": oct(st.st_mode & 0o7777),
        "uid": st.st_uid,
        "gid": st.st_gid,
        "mtime": datetime.fromtimestamp(st.st_mtime).astimezone()
        .isoformat(timespec="seconds"),
        "sha256": sha256_file(path) if os.path.isfile(path) else None,
    }


def stat_or_absent(path: str) -> dict:
    st = file_stat(path)
    if st is None:
        return {"exists": False, "path": path}
    st["path"] = path
    return st


# ---------------------------------------------------------------- shell rc

def collect_shell_rc(home: str, user: str) -> dict:
    out = {"home": home, "files": {}, "skel": {}, "other_homes": {}}
    for name in RC_CANDIDATES:
        p = os.path.join(home, name)
        st = stat_or_absent(p)
        if st.get("exists"):
            st["content"] = read_text(p)
            skel_p = os.path.join(SKEL, name)
            skel_txt = read_text(skel_p)
            st["skel"] = stat_or_absent(skel_p)
            if st.get("content") is not None and skel_txt is not None:
                a = st["content"].splitlines()
                b = skel_txt.splitlines()
                sm = difflib.SequenceMatcher(None, b, a)
                added = removed = 0
                added_lines = []
                for tag, i1, i2, j1, j2 in sm.get_opcodes():
                    if tag in ("insert", "replace"):
                        added += j2 - j1
                        if len(added_lines) < 80:
                            added_lines.extend(a[j1:j2])
                    if tag in ("delete", "replace"):
                        removed += i2 - i1
                st["diff_vs_skel"] = {
                    "added_lines": added, "removed_lines": removed,
                    "identical": a == b,
                    "added_line_text": added_lines[:80],
                }
            else:
                st["diff_vs_skel"] = {"identical": None,
                                      "note": "skel counterpart missing "
                                              "or unreadable"}
        out["files"][name] = st

    # Root + any other login homes: presence/sha only (flag, not content).
    homes = {"/root": "/root"}
    for d in sorted(glob.glob("/home/*")):
        if os.path.isdir(d):
            homes[d] = d
    for h in homes:
        if os.path.abspath(h) == os.path.abspath(home):
            continue
        entry = {}
        for name in RC_CANDIDATES:
            p = os.path.join(h, name)
            st = file_stat(p)
            if st:
                entry[name] = {"size": st["size"], "sha256": st["sha256"],
                               "mode": st["mode"]}
        if entry:
            out["other_homes"][h] = entry

    prof_d = sorted(os.path.basename(p)
                    for p in glob.glob("/etc/profile.d/*")
                    if os.path.isfile(p))
    out["etc_profile_d"] = prof_d
    return out


# --------------------------------------------------------------- packages

def collect_packages() -> dict:
    out = {}
    out["dpkg_status"], rc = sh(
        "dpkg-query -W -f='${db:Status-Status} ${binary:Package}\\n' "
        "2>/dev/null | awk '$1==\"installed\" {print $2}' | sort -u")
    pkgs = [l for l in out["dpkg_status"].splitlines() if l.strip()]
    out["dpkg_count"] = len(pkgs)
    out["dpkg_sha256"] = sha256_bytes("\n".join(pkgs).encode())
    out["dpkg"] = pkgs
    out.pop("dpkg_status")

    for mark in ("showmanual", "showauto"):
        txt, rc = sh(f"apt-mark {mark} 2>/dev/null")
        items = sorted(l.strip() for l in txt.splitlines() if l.strip()
                       and not l.startswith("__error__"))
        out[f"apt_mark_{mark}"] = items
        out[f"apt_mark_{mark}_count"] = len(items)

    txt, rc = sh("command -v pipx >/dev/null && pipx list --short "
                 "2>/dev/null || echo __no_pipx__")
    out["pipx"] = [l.strip() for l in txt.splitlines()
                   if l.strip() and l.strip() != "__no_pipx__"
                   and not l.startswith("__error__")]

    pip_freeze = {}
    for label, cmd in (
        ("pip_user", "python3 -m pip list --user --format=freeze "
                     "2>/dev/null"),
        ("pip_all", "python3 -m pip list --format=freeze 2>/dev/null"),
    ):
        txt, rc = sh(cmd)
        pip_freeze[label] = sorted(l.strip() for l in txt.splitlines()
                                   if l.strip()
                                   and not l.startswith("__error__"))
    out["pip"] = pip_freeze
    return out


# ---------------------------------------------------------------- ssh keys

def key_fingerprint(b64: str) -> str | None:
    try:
        raw = base64.b64decode(b64)
        return "SHA256:" + base64.b64encode(
            hashlib.sha256(raw).digest()).decode().rstrip("=")
    except Exception:
        return None


KEY_TYPES = ("ssh-ed25519", "ssh-rsa", "ecdsa-sha2-nistp256",
             "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521",
             "sk-ssh-ed25519@openssh.com", "sk-ecdsa-sha2-nistp256@openssh.com")


def parse_authkeys_line(line: str) -> dict | None:
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    tokens = line.split()
    ktype = None
    kidx = -1
    for i, t in enumerate(tokens):
        if t in KEY_TYPES:
            ktype = t
            kidx = i
            break
    if ktype is None or kidx + 1 >= len(tokens):
        return {"unparsed": line[:200]}
    options = " ".join(tokens[:kidx]) if kidx > 0 else ""
    comment = " ".join(tokens[kidx + 2:]) if len(tokens) > kidx + 2 else ""
    return {
        "type": ktype,
        "fingerprint": key_fingerprint(tokens[kidx + 1]),
        "options": options or None,
        "comment": comment or None,
    }


def collect_ssh_keys(home: str, user: str) -> dict:
    out = {"authorized_keys_files": [], "host_identities": {}}

    ak_paths = set(glob.glob("/home/*/.ssh/authorized_keys"))
    ak_paths.add("/root/.ssh/authorized_keys")
    ak_paths.add(os.path.join(home, ".ssh", "authorized_keys"))
    for p in sorted(ak_paths):
        txt = read_text(p)
        if txt is None:
            continue
        keys = []
        for line in txt.splitlines():
            k = parse_authkeys_line(line)
            if k:
                keys.append(k)
        st = file_stat(p) or {}
        owner = ""
        try:
            owner = pwd.getpwuid(st.get("uid", -1)).pw_name
        except KeyError:
            pass
        out["authorized_keys_files"].append({
            "path": p, "owner": owner or None,
            "mode": st.get("mode"), "lines": len(keys), "keys": keys,
        })

    # Host's own pubkey identities (mesh-sync model uses the first of
    # id_ed25519 / id_cascade as the outbound identity).
    ssh_dir = os.path.join(home, ".ssh")
    idents = {}
    for pub in sorted(glob.glob(os.path.join(ssh_dir, "*.pub"))):
        txt = read_text(pub)
        if not txt:
            continue
        k = parse_authkeys_line(txt.splitlines()[0] if txt else "")
        if k and "fingerprint" in k:
            idents[os.path.basename(pub)] = {
                "fingerprint": k["fingerprint"],
                "type": k.get("type"),
                "comment": k.get("comment"),
            }
    out["host_identities"] = idents
    return out


# --------------------------------------------------------------- firewall

def _ruleset_digest(cmd: str) -> dict:
    txt, rc = sh(cmd, timeout=40)
    lines = txt.splitlines()
    return {
        "rc": rc,
        "lines": len(lines),
        "sha256": sha256_bytes(txt.encode()),
        "head": lines[:MAX_RULESET_HEAD],
    }


def collect_firewall() -> dict:
    out = {"tools": {}, "units": {}, "ufw_conf": {}, "ufw_default": {},
           "ufw_status": None,
           "nft": None, "iptables": None, "ip6tables": None,
           "tailscale_serve": None, "tailscale_funnel": None}
    for t in FIREWALL_TOOLS:
        path, _ = sh(f"command -v {t} 2>/dev/null")
        out["tools"][t] = path.strip() or None
    for u in FIREWALL_UNITS:
        en, _ = sh(f"systemctl is-enabled {u} 2>/dev/null")
        ac, _ = sh(f"systemctl is-active {u} 2>/dev/null")
        out["units"][u] = {"enabled": en.strip() or "unknown",
                           "active": ac.strip() or "unknown"}
    for conf_path, key in (("/etc/ufw/ufw.conf", "ufw_conf"),
                           ("/etc/default/ufw", "ufw_default")):
        conf = read_text(conf_path)
        if conf:
            for line in conf.splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    out[key][k.strip()] = v.strip()
    txt, rc = sh("ufw status verbose 2>&1 | head -120")
    out["ufw_status"] = {"rc": rc, "text": txt.strip()}
    if out["tools"].get("nft"):
        out["nft"] = _ruleset_digest("nft list ruleset 2>&1")
    if out["tools"].get("iptables"):
        out["iptables"] = _ruleset_digest("iptables-save 2>&1")
        out["ip6tables"] = _ruleset_digest("ip6tables-save 2>&1")
    txt, _ = sh("tailscale serve status 2>&1 | head -40")
    out["tailscale_serve"] = txt.strip()
    txt, _ = sh("tailscale funnel status 2>&1 | head -40")
    out["tailscale_funnel"] = txt.strip()
    return out


# ------------------------------------------------------------------- cron

def collect_cron() -> dict:
    out = {"user_crontabs": {}, "etc_crontab": None, "cron_d": {},
           "run_parts": {}, "anacrontab": None}
    spool = "/var/spool/cron/crontabs"
    for p in sorted(glob.glob(os.path.join(spool, "*"))):
        if os.path.isfile(p):
            out["user_crontabs"][os.path.basename(p)] = read_text(p)
    out["etc_crontab"] = read_text("/etc/crontab")
    cron_d_paths = []
    for p in sorted(glob.glob("/etc/cron.d/*")):
        if os.path.isfile(p):
            out["cron_d"][os.path.basename(p)] = read_text(p)
            cron_d_paths.append(p)
    out["cron_d_pkg_owner"] = pkg_owners(cron_d_paths)
    for d in CRON_SPOLL_DIRS:
        if os.path.isdir(d):
            out["run_parts"][d] = sorted(
                os.path.basename(x) for x in glob.glob(d + "/*")
                if os.path.isfile(x) or os.path.islink(x))
    out["anacrontab"] = read_text("/etc/anacrontab")
    return out


def pkg_owners(paths: list[str]) -> dict[str, str | None]:
    """dpkg-query -S ownership for a set of absolute paths.

    Returns {path: 'pkg1,pkg2' | None} — None means locally created
    (no package owns it), which is exactly the straggler signal the
    report side needs for logrotate.d / cron.d entries.
    """
    out: dict[str, str | None] = {p: None for p in paths}
    if not paths:
        return out
    txt, rc = sh("dpkg-query -S " + " ".join(
        "'" + p.replace("'", "'\\''") + "'" for p in paths)
        + " 2>/dev/null")
    for line in txt.splitlines():
        if line.startswith("diversion"):
            continue
        # "pkg(s): /path" — the path is after the LAST ': /' because the
        # pkg list itself may contain ':' (pkg:arch multiarch names).
        idx = line.rfind(": /")
        if idx == -1:
            continue
        pkgs = line[:idx].rstrip(":")
        path = line[idx + 2:]
        if path in out:
            out[path] = pkgs
    return out


# -------------------------------------------------------------- logrotate

def collect_logrotate() -> dict:
    out = {"logrotate_conf_head": None, "entries": {}}
    conf = read_text("/etc/logrotate.conf")
    if conf:
        out["logrotate_conf_head"] = "\n".join(conf.splitlines()[:60])
    lr_paths = []
    for p in sorted(glob.glob("/etc/logrotate.d/*")):
        if not os.path.isfile(p):
            continue
        name = os.path.basename(p)
        txt = read_text(p, cap=MAX_LOGROTATE_CONTENT_LINES * 200)
        content = txt.splitlines()[:MAX_LOGROTATE_CONTENT_LINES] \
            if txt is not None else None
        st = file_stat(p) or {}
        out["entries"][name] = {
            "size": st.get("size"), "sha256": st.get("sha256"),
            "mode": st.get("mode"), "content": content,
        }
        lr_paths.append(p)
    out["pkg_owner"] = pkg_owners(lr_paths)
    return out


SECTIONS = {
    "shell_rc": collect_shell_rc,
    "packages": lambda h, u: collect_packages(),
    "ssh_keys": collect_ssh_keys,
    "firewall": lambda h, u: collect_firewall(),
    "cron": lambda h, u: collect_cron(),
    "logrotate": lambda h, u: collect_logrotate(),
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--home", default=None,
                    help="home dir to census (default: ~ of euid user)")
    ap.add_argument("--user", default=None,
                    help="login user name (default: euid pw_name)")
    args = ap.parse_args()

    euid = os.geteuid()
    if args.user is None:
        try:
            args.user = pwd.getpwuid(euid).pw_name
        except KeyError:
            args.user = os.environ.get("USER", "unknown")
    if args.home is None:
        try:
            args.home = pwd.getpwuid(euid).pw_dir
        except KeyError:
            args.home = os.path.expanduser("~")

    doc = {
        "host": socket.gethostname(),
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "collector": "host-config-census.py",
        "euid": euid,
        "user": args.user,
        "home": args.home,
    }
    try:
        rel = read_text("/etc/os-release") or ""
        for line in rel.splitlines():
            if line.startswith("PRETTY_NAME="):
                doc["os"] = line.split("=", 1)[1].strip().strip('"')
    except Exception:
        pass

    for name, fn in SECTIONS.items():
        try:
            doc[name] = fn(args.home, args.user)
        except Exception as e:  # a broken probe must not kill the census
            doc[name] = {"error": f"{type(e).__name__}: {e}"}

    json.dump(doc, sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
