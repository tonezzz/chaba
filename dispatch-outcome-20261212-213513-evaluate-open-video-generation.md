# Dispatch outcome — spike-tela-minimax-h3-ref2va-fl2va-video-54003c

## What changed

Commit `73d1e1539ff` on `dispatch/20261212-213513-evaluate-open-video-generation` (6 files, +449):

- `docs/ssot/jobs/devnest/2026-12-12-tela-minimax-h3-colab-l4-eval.yml` — full eval record / verdict.
- `scripts/colab/packs/tela-ref2va-swap/` — new Colab pack (`pack.yml`, `render.py`, `inputs/swap_prompt.txt`). `needs.gpu_gb: 20` makes it refuse every T4 runtime (15GB) and claim only on L4 (23.7GB)+. Prep installs the Tela fatbin, stages ~30GB of public HF weights Drive-cache-first (`colab-cache/tela-h3-int4`, `.complete` marker, HF fallback + best-effort archive), fetches the Pika-H3-Flex Ref2VA asset set, and renders one 73-frame 1280x704 character swap with a VRAM watcher and report artifacts.
- `scripts/colab/colab-t4-connect.mjs` — new `COLAB_GPU_TYPE` env: when set (e.g. `L4`), the script opens Runtime → Change runtime type and picks that accelerator before connecting. Default empty = current T4 behavior, byte-for-byte. Every step logs `gpu-type` events; all failures degrade to the existing type. **Untested live** — Colab dialog DOM drifts; first L4 boot needs one supervised check.
- `ansible/files/playlive/colab-t4-connect.service.j2` — commented `COLAB_GPU_TYPE=L4` env line.

## Result / verdict

**GO on L4, NO-GO on T4.** The disqualifier is GPU architecture, not VRAM: Tela ships prebuilt fatbins for sm_86/sm_89/sm_120/sm_121 only (RTX 30/40/50). Colab T4 is sm_75 — the binary cannot run there at any memory budget, so the field report's "13.8GB borderline on T4" framing is moot. L4 (sm_89, 23.7GB) is the minimum Colab GPU and matches the report exactly. All required weights are public/ungated (~30.3GB total). The 6-step `pika_h3_flex_ref2va_v1_bf16` speed LoRA used in Tela's examples could not be located on HF — spike runs `--lora none --steps 20`.

No clip was rendered: that needs (a) L4 entitlement verification (`colab new --gpu L4` or the runtime picker — account is AI Pro ~200 CCU but entitlement is per-account), (b) a supervised first L4 boot, and (c) CU spend approval — all real gates. A board request with options was raised on the card.

Also found: `gdrive:ada-nest/queue/runner.py` is still the 2026-12-07 pre-hardening copy — the merged quota ledger (pack-costs/quota-events/quota-status, `COLAB_MONTHLY_GPU_MIN`/`COLAB_QUOTA_ENFORCE`) is NOT live. Deploy needs approval; flagged on the card. The pack was deliberately NOT pushed to `ada-nest/packs/` — a permanently-pending pack would inflate every T4 runner's quota pending estimate by its `est_s`.

Prior failures were executor-envelope infra (opencode S3 lane unadmissible), not the task — this run is the first real attempt.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/ssot/jobs/devnest/2026-12-12-tela-minimax-h3-colab-l4-eval.yml'))"` — verdict record parses.
- `sh -n` on extracted `prep:`/`run_sh:` and `python3 -m py_compile render.py`; `node --check colab-t4-connect.mjs`.
- Card comms carry the verdict + request id `verdict-written-t4-cannot-run-tela-sm-75-cd9704`.

## lessons:

- CUDA-engine GPU floors: check compute-arch (sm_XX) BEFORE VRAM — Tela's sm_86+ fatbin makes Colab T4 (sm_75) a hard no regardless of the 13.8GB<16GB fit.
- `needs.gpu_gb` is a claim-time floor vs nvidia-smi total — a high-floor pack is a safe "future-GPU-only" staging mechanism, but a pending pack inflates quota pending estimates until it completes.
- sfumato-ai/tela + MiniMax-H3-INT4 stack is fully public/ungated on HF (~30GB for Ref2VA swap: 11.8 DiT + 14.7 W4A8 text encoder + 3.4 VAEs); six-section prompt format is mandatory for Ref2VA.
- google-colab-cli accepts `--gpu L4` (single-shape, entitlement-gated — 400 = no quota); AI Pro accounts get the ~200 CCU allotment recorded in queue-runner comments.
- Pre-commit fast gate `test_warmup_cap_when_prep_hangs` is timing-flaky (5.49s vs <5s bound) — passes on retry; not related to colab pack changes.
