#!/usr/bin/env python3
"""nvidia-driver-drift — kernel-module vs userspace driver check (MEM-1887).

The 2026-12-06 omen incident: userspace nvidia libs were upgraded to
595.112.07 while the kernel still ran module 595.99.02 — NVML reported
"Driver/library version mismatch", ollama silently fell back to CPU-only,
and GPU embedding was dead for days with no alert.

Runs ON the GPU host. Exits 2 (-> timer-alert -> card) when:
  - /proc/driver/nvidia/version exists (kernel module loaded) but
    nvidia-smi fails or reports a different driver_version
  - nvidia-smi reports a version but no kernel module is loaded
Exits 0 when there is no NVIDIA kernel module (non-GPU host) or versions
match. Env: NVIDIA_SMI (default nvidia-smi), timeout 15s.
"""
import os
import re
import subprocess
import sys

PROC_VERSION = "/proc/driver/nvidia/version"
SMI = os.environ.get("NVIDIA_SMI", "nvidia-smi")
TIMEOUT = 15


def fail(msg):
    print(f"nvidia-driver-drift: FAIL {msg}")
    return 2


def kernel_module_version():
    try:
        with open(PROC_VERSION) as f:
            text = f.read()
    except OSError:
        return None
    m = re.search(r"Kernel Module\s+(?:for \S+\s+)?([0-9]+\.[0-9]+\.[0-9]+)", text)
    return m.group(1) if m else "unknown"


def userspace_version():
    try:
        out = subprocess.run(
            [SMI, "--query-gpu=driver_version", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f"nvidia-smi failed: {e}"
    if out.returncode != 0:
        return None, f"nvidia-smi rc={out.returncode}: {out.stderr.strip()[:200]}"
    line = out.stdout.strip().splitlines()
    return (line[0].strip() if line else ""), None


def main():
    kver = kernel_module_version()
    uver, err = userspace_version()

    if kver is None and uver is None:
        # No kernel module AND nvidia-smi can't answer — not a GPU host,
        # or driver fully absent. Not this check's problem.
        print("nvidia-driver-drift: no nvidia kernel module, nvidia-smi unavailable — skip")
        return 0
    if kver is None:
        return fail(f"nvidia-smi reports driver {uver} but no kernel module loaded "
                    f"(GPU driver not bound — check dkms/secure-boot)")
    if uver is None:
        return fail(f"kernel module {kver} loaded but {err} — "
                    f"userspace/kernel mismatch (reboot or driver reinstall needed)")
    if uver != kver:
        return fail(f"driver mismatch: kernel module {kver} vs userspace {uver} "
                    f"(reboot-required or partial upgrade — NVML will refuse)")

    print(f"nvidia-driver-drift: OK kernel={kver} userspace={uver}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
