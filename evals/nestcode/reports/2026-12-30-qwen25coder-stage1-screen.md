# NestCode stage-1 screen — qwen2.5-coder:7b (code-tuned ≤8B candidate)

Date: 2026-12-30 · Card: `nestcode-qwen3-coder-8b-stage1` ·
Dispatch: `20261230-064527-context-evals-nestcode-two-sta` (con01)
Follow-up to: `2026-12-30-p0-followup-reps-ref-tests.md`

## Status: BLOCKED on host availability — screen not run

### Spec deviation: model tag

`qwen3-coder:8b` does **not exist** on the ollama registry — the
qwen3-coder library only ships `30b` (30B-A3B MoE) and `480b`
(480B-A35B) tags. Per the card's own fallback, the candidate is
**`qwen2.5-coder:7b`** (Qwen2.5-Coder-7B-Instruct, ~4.7 GiB Q4_K_M),
verified present on ollama.com.

### What happened

1. **tony-omen pull started ~06:47** — `ollama pull
   qwen2.5-coder:7b` via `/home/tony/ollama/bin/ollama` reached ~83%
   (3.9/4.7 GB at ~25-70 MB/s).
2. **~06:50 tony-omen went off the tailnet** mid-pull — 100% packet
   loss, `tailscale status` shows offline. Confirmed host-down, not a
   tailnet fault: from tony-dell (same LAN, 192.168.2.67) ping to all
   three known omen addresses (.86 eno1, .84/.83 wlo1) gets 100% loss.
   Last host-status heartbeat (~06:44, ada-nest-heartbeats) reported
   load_1m=**102** on 12 cores,
   ollama_ok=true, disk_free 55G. Prior context: `/home` was already
   critical (card `disk-auto-tony-omen-home`, review) and
   `nvidia-cdi-refresh` carries a pending-reboot action in
   ssot.audit.hosts.yml. Ollama pull blobs are resumable — rerun
   `ollama pull qwen2.5-coder:7b` after the host returns.
3. Outage carded: **OPS-3704 `tony-omen-offline-20261230`** (needs
   physical check if it doesn't self-recover).

### Alternate-host survey (all rejected)

| host | verdict |
|------|---------|
| con01 ollama (`100.72.146.39:11434`) | Pulled qwen2.5-coder:7b OK, but CPU inference measured **~15 s/token** under existing load (embed server + routers saturating 8 cores; embed lane already ~75% failing BEFORE the test — pre-existing). 22 screen calls ≈ 10+ h and degrades the prod embed upstream → aborted, model unloaded (`keep_alive=0`), blob left on disk (4.7 GB of 112 GB free). |
| tony-dell ollama (`100.68.142.13:11446`) | 14 GB RAM ~1 GB free, no GPU — cannot fit 7B. |
| idc02 ollama | 4 cores at load ~6, embed-role host — same contention class as con01, fewer cores. |
| mn01 | No ollama; 7 GB RAM — too small. |
| kk-mac | Gated lane host (heartbeat admission/memory guard/quiet-hours); tailnet :11434 not answering — out of scope for an eval pull. |

### Commands (ready to run when omen returns)

```bash
# 1. resume pull (blobs resume)
ssh tony-omen '/home/tony/ollama/bin/ollama pull qwen2.5-coder:7b'

# 2. stage-1 screen — 11 tasks x {pc,pct} = 22 calls
python3 evals/nestcode/stage1_screen.py \
  --ollama http://tony-omen.taila0626a.ts.net:11434 \
  --models qwen2.5-coder:7b --templates pc,pct \
  --corpus evals/nestcode/rust-tasks.jsonl \
  --out evals/nestcode/results-stage1-screen-qwen2.5-coder-7b.jsonl

# 3. iff parse_ok >= ~80% — pc-arm eval, stage-1 local / stage-2 litellm
python3 evals/nestcode/run_eval.py --lang rust --arms pc \
  --corpus evals/nestcode/rust-tasks.jsonl --limit 11 \
  --backend ollama --stage1-backend ollama --stage2-backend litellm \
  --ollama http://tony-omen.taila0626a.ts.net:11434 \
  --stage1-model qwen2.5-coder:7b \
  --stage2-model gemini-3.5-flash-lite-free \
  --rust-host tony-dell \
  --rust-dir "~/nestcode-eval-q25c/crate" \
  --rust-target "~/nestcode-eval-q25c/target" \
  --fix-iters 3 --reps 2 \
  --out evals/nestcode/results-rust-p4-qwen25coder.jsonl
```

### Notes for the record

- Screen baseline for comparison (parent report): llama3.2:3b ~8%,
  hermes3:8b 64% (pc only), or-free-gemma31b 86%,
  gemini-3.5-flash-lite-free 100%. Gate for the eval arm: parse_ok
  >= ~80%.
- `or-free-north-code` (cohere/north-mini-code:free via litellm) is a
  code-specialized free hosted model — NOT a substitute for the local
  ≤8B question, noted only as a possible cheap probe if the local path
  stays blocked.
- tony-omen's GTX 1650 (4 GB) cannot fully hold a 7B Q4 — even on the
  spec host this model runs largely CPU + partial offload; expect
  screen-call latencies in the low minutes under load, not seconds.
