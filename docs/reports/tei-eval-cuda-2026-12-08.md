# TEI-CUDA bge-m3 eval — tony-omen GTX 1650 (2026-12-08)

Card: `tei-cuda-leg-vram-budget` (follow-up to SYS-2038 /
`tei-hf-serving-eval`). Precondition met: SYS-2038 Phase B parity
min-cosine 0.999553 ≥ 0.999.

Companion to `tei-eval-2026-12-07.md` — same 420-doc corpus incl. the
120-doc Thai slice, same eval script (`scripts/ada/tei-vs-ollama-eval.py`,
cached state `tony-omen:/tmp/tei-eval.json`).

## Verdicts up front

| question | answer |
|---|---|
| TEI-CUDA vector parity vs ollama bge-m3? | **PASS** — min cosine 0.999545, mean 0.999961 (n=420, fp16 costs nothing vs the fp32-ish CPU leg's 0.999553). |
| TEI-CUDA faster than resident ollama-GPU? | **No** — single-doc latency ties (~1.14 s p50 vs 1.20 s), batch throughput is ~2× *worse* (0.48–0.67 docs/s vs 1.19–1.34 docs/s). |
| Pool admission? | **NO** — no perf win over the already-resident ollama model, and it costs +1.29 GiB VRAM on a 4 GiB card that already thrashes (its init lost the VRAM race ~10 times tonight). |
| moondream on omen GPU for ADA_VISION? | **NO flip** — cold describe took **309 s** (model forced ~75 % CPU-offload because the card is full). Worse than the ~20 s idc03-CPU blocker it was meant to beat. Revisit after the ITEM-2 VRAM budget lands and chat models actually release. |

## Conditions of measurement (honest caveat)

Omen was heavily contended all evening: load avg 20–60 on 12 cores
(open-jev python alone ~91 % CPU for 2 days), `qwen3:14b` — an
undeclared model serving live idc03 traffic — re-loading into VRAM every
1–5 min (see ITEM 2 for why: env `OLLAMA_KEEP_ALIVE=-1` pins it
*forever*, observed `expires_at` year 2319). Numbers below are "worst
real window", not a clean bench; that is also the production reality
this card is deciding for. For reference, SYS-2038's contended-window
baselines: ollama p50 3320 ms / 1.17–1.36 docs/s; TEI-CPU ~0.13–0.15
docs/s.

## ITEM 1 — TEI-CUDA results

Deployment: `tei-embed-bge-m3-cuda.container` quadlet,
`ghcr.io/huggingface/text-embeddings-inference:turing-1.10.1` (pinned),
tailnet-only `100.75.102.88:11440`, shares `tei-hf-cache` volume with the
CPU leg. GPU injection: `AddDevice=nvidia.com/gpu=all` (CDI) — see
"GPU plumbing" below.

Runtime flags that made it fit (now in the repo quadlet):
`--dtype float16` (default fp32 load is ~2.6 GiB + workspace → OOM;
fp16 is ~1.29 GiB resident) and `--max-batch-tokens 4096` (shrinks
init-time workspace so the model wins the VRAM race at startup; does
throttle large internal batches — part of the throughput deficit).

| metric | ollama bge-m3 (GPU) | tei-cuda (fp16) | tei-cpu (from SYS-2038) |
|---|---|---|---|
| parity min cosine vs ollama | — | **0.999545** | 0.999553 |
| single embed p50 / p95 | 1198 / 2373 ms | 1140 / 2995 ms | ≫ slower (CPU ONNX) |
| batch-32 docs/s | 1.19 | 0.48 | ~0.15 |
| batch-100 docs/s | 1.34 | 0.67 | ~0.15 |
| resident VRAM | ~0.6 GiB (bge-m3) | **1.29 GiB** | 0 (CPU) |
| cold start (contended) | n/a (resident) | ~50–60 s init | ~15 min warmup |
| RSS | ~3.3–5.2 GB | container cgroup ~38 MB (GPU-side) | ~3 GB peak |

Raw numbers: `results.perf["tei-cuda"]` in `omen:/tmp/tei-eval.json`
(17.5 MB; corpus+all three vector sets retained for any re-run).

## GPU plumbing findings (all codified)

- **Quadlet key**: `AddDevice=nvidia.com/gpu=all` — `Device=` is invalid;
  ambient `device=[...]` in `containers.conf` is NOT applied to quadlet
  runs.
- **`/etc/cdi/nvidia.yaml` is stale** — mounts
  `/run/nvidia-persistenced/socket` while nvidia-persistenced is masked;
  every `--device nvidia.com/gpu=all` start dies at crun "cannot stat".
  Fix: `nvidia-ctk cdi generate --output ~/.config/cdi/nvidia.yaml` +
  `cdi_spec_dirs=["/home/tony/.config/cdi"]` in the user containers.conf.
  Codified: `ansible/files/tony-omen/containers-conf/containers.conf` +
  idempotent generate task in `tony-omen-user-services.yml`.
- Legacy `nvidia-container-runtime-hook` cannot work rootless
  (`bpf_prog_query(BPF_CGROUP_DEVICE): EPERM`) — CDI is the only path.
- Orphaned `llama-server` processes survive ollama's model table
  (observed a 1.3 GiB VRAM zombie not in `/api/ps`) — check
  `nvidia-smi --query-compute-apps` before trusting free-VRAM math.

## ITEM 2 — VRAM budget (repo + ansible, not yet applied live)

Mechanism verified on ollama 0.40.3: there is **no per-model
keep_alive** in the store (`PARAMETER keep_alive` in a Modelfile is
rejected). So: env `OLLAMA_KEEP_ALIVE` becomes the *finite default* and
the one model that must stay pinned gets it at request level.

- `ollama-tune.yml`: tony-omen `OLLAMA_KEEP_ALIVE` `-1` → `15m`
  (chat/vision self-release 15 min after last call).
- `ollama-warm-bge.sh` now sends `"keep_alive":-1` on its embed warm —
  plus NEW `ollama-warm-bge.timer` (every 10 min < 15 min expiry) which
  re-pins bge-m3, because ordinary pool calls slide the expiry to
  now+15m.
- `10-keepalive.conf` drop-in retired (absent-task in
  `tony-omen-user-services.yml`); env `-1` was the actual thrash source —
  it pinned *every* model forever (qwen3:14b observed with
  `expires_at` year 2319).
- `ssot.gpu.yml`: new `vram_budget` block for omen (4096 MiB total;
  embed pin ~0.6 GiB; chat/vision ephemeral; TEI-CUDA ~1.3 GiB *if*
  adopted) — supersedes the stale 2026-07 "one GPU workload" note.
- `ssot.ollama-models.yml`: per-model `keep_alive` intent hints.
- Apply is gated and NOT run in this card: `ollama-tune.yml` needs
  `-e ollama_tune_approved=true -e card_id=...`; restarting ollama drops
  the bge-m3 pin briefly — a real (seconds) embed-pool blip, so it
  belongs in a maintenance window.

## ITEM 3 — moondream decision support

- **omen GPU**: cold describe **309 s** — moondream (1.7 GB) could only
  get 0.49 GiB VRAM (card full: TEI 1.29 + chat model 1.3 + baseline
  ~0.4), so it mostly ran on CPU anyway, slower than a quiet CPU host.
- **idc03 CPU**: call timed out >380 s — the box was saturated; the
  documented ~20 s cold blocker is real-or-worse under its current load.
- Verdict: no flip to `ADA_VISION_BASE_URL=omen:11434/v1`. The correct
  order is: land the VRAM budget (ITEM 2 apply) → re-measure moondream
  with the card actually free → then decide. A follow-up card should
  carry that.
- Bench tool for the re-run: `scripts/ada/vision-moondream-bench.py`
  (mirrors `vision_describe.py` call shape; cam frames via go2rtc
  `127.0.0.1:1984/api/frame.jpeg?src=omen_cam` — note only `omen_cam`
  produced frames; `ip_cam_65`/`xiaomi_*` streams return 0 bytes).

## Follow-ups

- Apply window for ollama-tune.yml (omen 15m) +
  tony-omen-user-services.yml (warm-bge timer, drop-in retire,
  containers.conf/CDI) — coupled apply, either order, both needed.
- qwen3:14b is an undeclared squatter on omen serving real idc03
  traffic — either declare it in `ssot.ollama-models.yml` with a VRAM
  consequence or move that leg to a bigger host.
- open-jev python on omen ~91 % CPU for 2 days — separate problem,
  unrelated to this card, but it poisons every bench on this host.
