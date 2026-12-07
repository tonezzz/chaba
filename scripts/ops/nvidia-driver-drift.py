#!/usr/bin/env python3
"""nvidia-driver-drift — kernel-module vs userspace version watch.

card embed-upstream-health-watch (MEM-1887, 2026-12-06), check (b).
OPS-1882 class: on 2026-12-06 tony-omen ran userspace nvidia 595.112.07
against a still-loaded kernel module 595.99.02 — nvidia-smi died with
"Driver/library version mismatch", ollama kept inferring on CUDA while
the management plane was blind, and the embed-pool omen upstream
flatlined for days before anyone looked. /var/run/reboot-required was
already set; nothing watched for it.

Each tick (systemd job, ~30min, on the GPU host — tony_omen today):

  1. Kernel module version — /proc/driver/nvidia/version
     ("NVRM version: NVIDIA UNIX x86_64 Kernel Module  <ver>").
     Missing file + installed userspace = module-not-loaded finding.
  2. Userspace version — modal upstream version across installed
     nvidia-*/libnvidia-* driver packages (dpkg-query). A split
     userspace (two driver versions installed at once) is its own
     finding — partial-upgrade drift.
  3. nvidia-smi --query-gpu=driver_version — best-effort probe; on
     mismatch it fails with the NVML error, which is quoted into the
     alert detail as confirmation. Never a finding by itself.
  4. /var/run/reboot-required(+.pkgs) — pending reboot whose package
     list touches nvidia or the kernel image stack.

Findings -> deduped board-api /inbox entries (never Telegram), at most
once per ALERT_REPEAT_H per condition. Exit 0 on a completed check —
findings ride the inbox, not the exit code (OPS-0581 contract).

Hosts with no nvidia driver at all exit 0 silently — the script is
fleet-safe if the job is ever pointed elsewhere.

Env:
  NVD_PROC_NVIDIA_VERSION  default /proc/driver/nvidia/version
  NVD_REBOOT_REQUIRED      default /var/run/reboot-required
  NVD_REBOOT_PKGS          default /var/run/reboot-required.pkgs
  NVD_NVIDIA_SMI           nvidia-smi path (default: PATH lookup,
                           "off" disables the probe)
  NVD_DPKG_QUERY           dpkg-query path (default /usr/bin/dpkg-query,
                           "off" disables the userspace leg)
  NVD_SMI_TIMEOUT_S        nvidia-smi probe timeout (default 10 — a
                           wedged NVML can hang; the probe is detail,
                           not a gate)
  NVD_ALERT_REPEAT_H       inbox dedup window per condition (default 24)
  NVD_STATE                state file (default
                           ~/.local/state/nvidia-driver-drift.json)
  BOARD_API                board-api base (default
                           https://idc03.taila0626a.ts.net:10000)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
STATE = Path(os.environ.get(
    "NVD_STATE", HOME / ".local/state/nvidia-driver-drift.json"))
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
PROC_VERSION = os.environ.get(
    "NVD_PROC_NVIDIA_VERSION", "/proc/driver/nvidia/version")
REBOOT_REQUIRED = os.environ.get(
    "NVD_REBOOT_REQUIRED", "/var/run/reboot-required")
REBOOT_PKGS = os.environ.get(
    "NVD_REBOOT_PKGS", "/var/run/reboot-required.pkgs")
SMI_TIMEOUT_S = float(os.environ.get("NVD_SMI_TIMEOUT_S", "10"))
ALERT_REPEAT_H = float(os.environ.get("NVD_ALERT_REPEAT_H", "24"))
LABEL = "NVIDIA driver drift (kernel module vs userspace)"
TAGS = ["ops", "monitor", "nvidia", "driver-drift", "gpu"]

# Driver-stack packages whose upstream version IS the userspace driver
# version. Metapackages (nvidia-driver-595-open) and the libs
# (libnvidia-compute-595, nvidia-utils-595) all carry the same upstream.
DRIVER_PKG_RE = re.compile(
    r"^(nvidia-(driver|utils|headless|kernel|dkms|persistenced|settings)"
    r"|libnvidia-(compute|decode|encode|fbc|gl|ml))")
REBOOT_RELEVANT_RE = re.compile(
    r"(?i)nvidia|linux-(image|modules|headers|generic|base)")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.isoformat()


def parse_ts(s: str):
    try:
        return datetime.fromisoformat(s)
    except Exception:
        return None


def load_state() -> dict:
    try:
        st = json.loads(STATE.read_text())
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st))
    tmp.replace(STATE)


def version_tuple(v: str):
    """'595.112.07' -> (595,112,7); non-numeric parts sort last."""
    parts = []
    for p in re.split(r"[.+_-]", v):
        parts.append(int(p) if p.isdigit() else 0)
    return tuple(parts)


def upstream_version(deb_ver: str) -> str:
    """Debian version -> upstream driver version.

    '595.112.07-0ubuntu0.26.04.1' -> '595.112.07'; strips epoch too.
    """
    v = deb_ver.split(":", 1)[-1]
    return v.split("-", 1)[0]


def kernel_module_version(path: str = PROC_VERSION) -> "str | None":
    try:
        text = Path(path).read_text()
    except OSError:
        return None
    m = re.search(r"Kernel Module\s+([0-9][0-9A-Za-z.]*)", text)
    return m.group(1) if m else None


def userspace_versions(dpkg: str = "/usr/bin/dpkg-query") -> dict:
    """{upstream_version: [package names]} across driver packages.

    Returns {} when dpkg is unavailable or no driver packages are
    installed — callers treat that as 'no nvidia userspace'.
    """
    if dpkg == "off" or not Path(dpkg).exists():
        return {}
    try:
        out = subprocess.run(
            [dpkg, "-W", "-f=${binary:Package}\t${Version}\n"],
            capture_output=True, text=True, timeout=20)
    except Exception:
        return {}
    if out.returncode != 0:
        return {}
    by_ver: dict[str, list[str]] = {}
    for line in out.stdout.splitlines():
        pkg, _, ver = line.partition("\t")
        name = pkg.split(":", 1)[0]
        if DRIVER_PKG_RE.match(name):
            by_ver.setdefault(upstream_version(ver), []).append(name)
    return by_ver


def smi_driver_version() -> "tuple[str | None, str]":
    """(driver_version, detail). detail carries the NVML error on failure —
    that error IS the mismatch signature, quoted into alerts."""
    smi = os.environ.get("NVD_NVIDIA_SMI", "")
    if smi == "off":
        return None, "probe disabled"
    path = smi or shutil.which("nvidia-smi") or "/usr/bin/nvidia-smi"
    if not Path(path).exists():
        return None, "nvidia-smi not installed"
    try:
        r = subprocess.run(
            [path, "--query-gpu=driver_version",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=SMI_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return None, f"nvidia-smi timed out after {SMI_TIMEOUT_S}s"
    except Exception as exc:
        return None, f"nvidia-smi error: {exc}"
    if r.returncode == 0:
        v = (r.stdout.strip().splitlines() or [""])[0].strip()
        return (v or None), "ok"
    err = (r.stderr.strip().splitlines() or ["?"])[0].strip()[:200]
    return None, f"nvidia-smi rc={r.returncode}: {err}"


def reboot_required() -> "tuple[bool, list[str]]":
    if not Path(REBOOT_REQUIRED).exists():
        return False, []
    pkgs = []
    try:
        pkgs = [l.strip() for l in
                Path(REBOOT_PKGS).read_text().splitlines() if l.strip()]
    except OSError:
        pass
    return True, pkgs


def file_inbox(text: str, priority: str = "high") -> bool:
    body = {"text": text, "label": LABEL, "priority": priority,
            "tags": TAGS, "owner": "tony"}
    try:
        req = urllib.request.Request(
            f"{BOARD_API}/inbox", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as e:
        sys.stderr.write(f"nvidia-driver-drift: inbox post failed: {e}\n")
        return False


def recently_alerted(st: dict, cond: str) -> bool:
    try:
        at = parse_ts((st.get("alerts") or {}).get(cond, ""))
        return bool(at) and (
            now_utc() - at).total_seconds() < ALERT_REPEAT_H * 3600
    except Exception:
        return False


def gather() -> dict:
    """Read-only snapshot of the driver state on this host."""
    by_ver = userspace_versions()
    return {
        "module": kernel_module_version(),
        "userspace": by_ver,               # {ver: [pkgs]}
        "userspace_modal": (Counter(
            {v: len(p) for v, p in by_ver.items()}).most_common(1)[0][0]
            if by_ver else None),
        "smi_version": None,               # filled by caller (slow)
        "smi_detail": "",
        "reboot_required": False,
        "reboot_pkgs": [],
    }


def evaluate(g: dict) -> list:
    """Return [(cond, priority, text)] findings."""
    findings = []
    module, usp = g["module"], g["userspace_modal"]
    by_ver = g["userspace"]
    n_pkg = sum(len(v) for v in by_ver.values())

    if module is None and not by_ver:
        return findings                     # no nvidia on this host

    detail_smi = ""
    if g.get("smi_detail"):
        detail_smi = f"; nvidia-smi: {g['smi_detail']}"

    if module is None:
        findings.append((
            "module-not-loaded", "high",
            f"nvidia userspace driver installed ({n_pkg} packages, "
            f"versions {sorted(by_ver)}) but {PROC_VERSION} is absent — "
            f"kernel module not loaded; GPU is unmanaged"
            f"{detail_smi}"))
    elif usp is not None and usp != module:
        direction = ("userspace AHEAD of kernel — reboot pending"
                     if version_tuple(usp) > version_tuple(module)
                     else "kernel module ahead of userspace")
        findings.append((
            "version-skew", "high",
            f"NVIDIA driver skew on {os.uname().nodename}: kernel "
            f"module {module} vs userspace {usp} — {direction}. "
            f"NVML 'Driver/library version mismatch' class (OPS-1882): "
            f"nvidia-smi fails while CUDA compute may keep working — "
            f"GPU management plane blind, embed/ollama upstreams at "
            f"risk. Reboot into the matching module or finish the "
            f"driver install.{detail_smi}"))

    if len(by_ver) > 1:
        split = ", ".join(f"{v} ({len(p)} pkgs)" for v, p in
                          sorted(by_ver.items()))
        findings.append((
            "userspace-split", "medium",
            f"nvidia userspace packages split across driver versions: "
            f"{split} — partial upgrade/drift on "
            f"{os.uname().nodename}{detail_smi}"))

    if g["reboot_required"]:
        relevant = [p for p in g["reboot_pkgs"]
                    if REBOOT_RELEVANT_RE.search(p)]
        # .pkgs absent/empty = can't attribute the pending reboot — on a
        # GPU host a bare reboot-required is still worth the medium note.
        # A .pkgs list with zero nvidia/kernel entries means the pending
        # reboot is unrelated (e.g. a desktop app update) — skip it.
        if by_ver and (relevant or not g["reboot_pkgs"]):
            findings.append((
                "reboot-pending", "medium",
                f"reboot pending on {os.uname().nodename} "
                f"(/var/run/reboot-required)"
                f"{': ' + ', '.join(relevant[:8]) + (' …' if len(relevant) > 8 else '') if relevant else ''}"
                f" — nvidia driver installed; schedule the reboot before "
                f"the next driver/kernel update leaves the loaded module "
                f"stale (OPS-1882 class){detail_smi}"))
    return findings


def main() -> int:
    global STATE, BOARD_API
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-alert", action="store_true",
                    help="check only, print verdict")
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--board-api", default=BOARD_API)
    ap.add_argument("--skip-smi", action="store_true",
                    help="skip the nvidia-smi probe (faster dry runs)")
    args = ap.parse_args()
    STATE = Path(args.state)
    BOARD_API = args.board_api.rstrip("/")

    st = load_state()
    g = gather()
    if not args.skip_smi:
        smi_env = os.environ.get("NVD_NVIDIA_SMI", "")
        if smi_env != "off":
            v, detail = smi_driver_version()
            g["smi_version"], g["smi_detail"] = v, detail
    rq, pkgs = reboot_required()
    g["reboot_required"], g["reboot_pkgs"] = rq, pkgs

    if g["module"] is None and not g["userspace"]:
        print("no nvidia driver on this host — nothing to check")
        save_state(st)
        return 0

    findings = evaluate(g)
    for line in (
            f"module={g['module']}",
            f"userspace={g['userspace_modal']} "
            f"({sum(len(v) for v in g['userspace'].values())} pkgs)",
            f"smi={g['smi_version'] or '-'} ({g['smi_detail']})",
            f"reboot_required={g['reboot_required']} "
            f"pkgs={len(g['reboot_pkgs'])}"):
        print(line)

    rc = 0
    alerts = st.setdefault("alerts", {})
    for cond, priority, text in findings:
        if args.no_alert:
            rc = 1
            print(f"ALERT {cond}: {text}")
            continue
        if recently_alerted(st, cond):
            print(f"alert muted (deduped): {cond}")
            continue
        if file_inbox(text, priority):
            alerts[cond] = iso(now_utc())
            print(f"alert filed: {cond}")
        else:
            rc = 1
            print(f"alert FAILED to file: {cond}", file=sys.stderr)

    active = {c for c, _, _ in findings}
    for cond in list(alerts):
        if cond not in active:
            alerts.pop(cond, None)
            print(f"recovered (silent): {cond}")

    save_state(st)
    return rc


if __name__ == "__main__":
    sys.exit(main())
