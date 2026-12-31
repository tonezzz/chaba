# Host iGPU evaluation, VA-API setup & benchmarks — 2026-12-30

Card: KNB-3747 (`host-igpu-efficiency-eval-report`, report-request). Wiki: `Education:Host-Igpu-Evaluation` (`lesson-8460dd243623`, MDDB `chaba-lessons`).

## Hosts
| host | iGPU | render node | VA-API |
|---|---|---|---|
| tony-dell | Intel HD 530 (Skylake) + AMD R5 340 | `/dev/dri/renderD128` (+ `renderD129` AMD) | iHD 26.1.2, 350–1150 MHz |
| mn01 | Intel HD 630 (Kaby Lake) | `/dev/dri/renderD128` | iHD 26.1.2, 350–1000 MHz |
| tony-omen | Intel UHD 630 (CoffeeLake) + GTX 1650 | `/dev/dri/renderD128` | iHD 26.1.2 with `LIBVA_DRIVER_NAME=iHD` |

Ansible playbooks: `infra/ansible/playbooks/configure-intel-igpu.yml`, `setup-apt-nopasswd.yml`; inventory group `[igpu_hosts]` (commit `f2f1bd7cb41`). `/etc/profile.d/vaapi.sh` sets `LIBVA_DRIVER_NAME=iHD` system-wide (converge with TTY Ansible run).

## VA-API encode/decode benchmarks (1080p30 H.264, 10s)
| host / mode | encode | decode |
|---|---|---|
| tony-dell VAAPI (`h264_vaapi qp23`) | 109 fps, 3.63x RT, 2.75s (GPU freq 350→583→350 MHz) | 31.8x RT, 0.31s |
| tony-dell CPU (`libx264 veryfast`) | ~43 fps, 1.44x RT, 6.89s | 27.1x RT, 0.36s |
| mn01 VAAPI | 129 fps, 4.31x RT, 2.32s (freq 350→517 MHz) | 24.2x RT, 0.41s |
| mn01 CPU | ~1.84x RT | 8.42x RT, 1.18s |

## Suitability
- **Good:** VA-API hardware encode/decode for CCTV/DVR (`vms-snap`, xmeye-vms) and sustained media pipelines; desktop compositing.
- **Not suitable:** trading calculations/backtests/ML (CPU/RAM or NVIDIA CUDA), and headless Chrome chart rendering (Aim #3 below).

## Aim #3 — trading chart A/B (tony-dell, Chrome 159 headless)
Canvas-2D chart workload (1920x1080, 1200 bars, rAF, 5s):
- `--disable-gpu`: 59.0 FPS, Chrome CPU ~48.7%, GPU freq 350–367 MHz (idle)
- `--enable-gpu --use-gl=egl --enable-features=VaapiVideoDecoder,CanvasOopRasterization`: 55.4 FPS, Chrome CPU ~77.6%, GPU freq 350 MHz (idle)
- WebGL context: unavailable in both modes.

**Verdict:** no measurable iGPU benefit for chart rendering; iGPU value is media offload.

## Addendum (2026-12-30, deeper dig)
- **Render-group gap fixed:** `tony-omen` had no `user:tony:rw-` ACL on `/dev/dri/renderD128` (only `gdm-greeter`), so non-root VA-API DRM failed; `configure-intel-igpu.yml` now adds `tony` to `render` on all three hosts (commit `c4f447fd204`).
- **Live engine telemetry:** `setup-apt-nopasswd.yml` grants NOPASSWD `/usr/bin/intel_gpu_top` (`92-tony-igpu-top`, commit `f6d6350f23f`). During mn01 1080p30 VA-API encode: Video engine **53.8% → 42.6% busy**, GPU freq 320/261 MHz, 0% idle after — hard proof of hardware video offload.
- **Media pipeline wiring — honest negative:** `vms-snap` is pure stdlib XWD+PNG (no H.264). `cast-desktop-run.sh` on tony-omen uses `libx264 ultrafast`; at its real settings CPU beats VA-API (720p10: 16.8x vs 12.8x; 540p5: 44.7x CPU vs 56.7x VA-API on a very light load). No production wiring warranted.
- **Aim #3 GUI confirmation:** Chrome on `:0` (non-headless) still WebGL=false; software 58.6 FPS / 45.1% CPU vs `--enable-gpu --use-gl=desktop` 51.2 FPS / 71.4% CPU. No chart-rendering benefit.
