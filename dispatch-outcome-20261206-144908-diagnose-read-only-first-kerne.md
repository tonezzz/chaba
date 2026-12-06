# Dispatch outcome — 20261206-144908 diagnose-read-only-first-kerne

Card: `omen-gpu-driver-mismatch` (OPS-1882, verify_only, runner mn01)
Branch: `dispatch/20261206-144908-diagnose-read-only-first-kerne`

## What happened

Diagnosed tony-omen's `nvidia-smi` "Driver/library version mismatch"
(NVML 595.112 vs kernel module 595.99.02) read-only over SSH, per spec.
Root cause: **stale loaded kernel module pending reboot** — userspace
was fully upgraded to 595.112.07 AND the on-disk modules for the
running kernel 7.0.0-44-generic were already 595.112.07
(`linux-modules-nvidia-595-open-7.0.0-44-generic` 7.0.0-44.44+1); only
the in-memory module was old. `/var/run/reboot-required` was set.
Secure Boot is enabled but irrelevant to the fix path — the prebuilt
Ubuntu-signed `linux-modules-nvidia` package needs no MOK/DKMS
(`/var/lib/dkms` empty, no dkms binary). Not a partial userspace
upgrade.

While diagnosis was in flight, a parallel session ran the governed
`ansible/playbooks/host-reboot.yml` against tony-omen (journal:
"Ansible-managed planned reboot (host-reboot.yml)" at 14:50:44 +07,
Tony-approved) and posted RESOLVED on the card at 14:52.

## Verification (independent, post-boot)

- `nvidia-smi` clean: driver 595.112.07, GTX 1650, kernel module now
  595.112.07 — mismatch gone.
- `ollama /api/ps`: `bge-m3:latest` size_vram=664000265 (~0.62GiB,
  fully VRAM-resident); journal confirms "offloaded 17/17 layers to
  GPU" on CUDA0.
- embed-pool-shim on idc03 (`:11436`, MEM-1881): omen upstream
  `100.75.102.88:11434` alive, consec=0, winning races again (wins
  +46 across 4 probes); raced embed probes 2.14s/2.83s/1.99s,
  last_ms ~2.8-3.4s under ~95% GPU bench load — a large drop vs the
  ~6.4s CPU-class degraded state (elevated vs 133ms idle because the
  box is loaded). idc02 upstream is separately circuit-dead — flagged
  in trail doc, unrelated to this card.
- Post-reboot units all up: ollama, open-jev (:8777), open-jev-student,
  openjev-student, jev-student (:8780), ada-whisper, plug-watch,
  ha-stall-watchdog, playlive-chrome; devin-* timers armed;
  gdm/greeter + chrome-remote-desktop session present. Only cosmetic
  failures: xdg-desktop-portal{,-gtk}, xfce4-notifyd.
- Prior card's idc03 follow-up already done: no
  `zzzzzzz-omen-down-fallback.conf` drop-in remains on
  embed-pool-shim.

## Changes

- `docs/ssot/jobs/infrastructure/2026-12-06-omen-nvidia-595-mismatch-reboot.yml`
  — trail doc (diagnosis, reboot provenance, verification evidence,
  follow-ups). Committed on the dispatch branch.
- Board: final verification comment on `omen-gpu-driver-mismatch`;
  scope-note comment on `omen-gpu-driver-mismatch-openjev-cpu-saturation`
  (its NVML premise is now stale; it still owns CPU saturation +
  bench-edu-manage concurrency cap).
- New card filed: `tony-omen-purge-stale-nvidia-package-rem-250547`
  (OPS-1885, backlog) — purge 14 rc-state nvidia remnants (580 stack,
  linux-modules-nvidia-595-open for dead kernels 27-43,
  nvidia-dkms-595-open 595.99.02, nvidia-persistenced 620.70.10).

## How to verify

```
ssh tony-omen 'nvidia-smi | head -4; cat /proc/driver/nvidia/version | head -1;
  curl -s localhost:11434/api/ps | python3 -m json.tool | grep -E "name|size_vram"'
ssh idc03 'curl -s http://100.102.134.91:11436/health | python3 -m json.tool'
```

Expect: nvidia-smi driver 595.112.07; NVRM 595.112.07; bge-m3
size_vram>0; omen upstream `dead:false, consec:0` and wins incrementing.

lessons:
- NVML "Driver/library version mismatch" can be a stale LOADED module:
  compare `modinfo` version of `/lib/modules/<kver>/.../nvidia.ko`
  against `/proc/driver/nvidia/version` before assuming a partial
  upgrade — on-disk 595.112.07 vs loaded 595.99.02 meant reboot-only.
- ollama CUDA inference keeps working while NVML is blind (llama.cpp
  uses libcuda directly): do not call the GPU dead from nvidia-smi
  alone — check `/api/ps` size_vram and `llama_prepare_model_devices`
  in `journalctl --user -u ollama`.
- `journalctl -b -1 | grep "System is rebooting"` names the reboot
  initiator — here it proved the governed `host-reboot.yml` path ran,
  not an outage.
- embed-pool-shim `/health` only binds the tailscale addr
  (`100.102.134.91:11436`), not 127.0.0.1 — curling localhost gives
  connection-refused, not an error body.
- tony-omen sudo for user tony is password-gated; only break-glass
  NOPASSWD (network/journalctl/isolate) — reboots go through
  `ansible/playbooks/host-reboot.yml` with `reboot_approved=true`.
