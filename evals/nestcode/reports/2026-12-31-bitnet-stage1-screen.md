# NestCode stage-1 screen — BitNet b1.58 2B4T (bitnet.cpp CPU, mn01)

Date: 2026-12-31 · Card: `nestcode-bitnet-cpp-unit` ·
Dispatch: `25691231-022746-context-ssot-nest-bench-yml-ne` (tony-dell,
attempt 2 — attempt 1 `25691231-020038` deployed the unit but committed
nothing; its devin process was still alive as a zombie and was killed)
Follow-up to: `2026-12-30-p0-followup-reps-ref-tests.md`,
`2026-12-30-qwen25coder-stage1-screen.md`

## Infra delivered (spec items 1-3)

- **Playbook**: `ansible/playbooks/mn01-bitnet-server.yml` + unit
  `ansible/files/mn01/user-units/bitnet-server.service`. User-scope
  systemd unit (no sudo), tailnet-bound
  `http://100.106.196.22:11680`, OpenAI-compatible `/v1/*` + `/completion`.
  Read-only report mode by default; apply gated
  (`-e mn01_bitnet_apply=true -e card_id=…`).
- **Host**: mn01 (i5-7400T, AVX2 only, **7.1GiB RAM / NO swap** — the
  card's "14GB" premise was stale; idc03 rejected: prod-approval host +
  embedding-only ollama policy). `MemoryMax=3G Nice=10 CPUWeight=50`
  makes the unit the preferred earlyoom victim; `Restart=always` heals
  SIGTERM. `loginctl linger=yes` → survives reboot.
- **Build**: microsoft/BitNet @ isHuangXin llama.cpp fork, cmake 3.31.8
  pinned tarball, `-DLLAMA_BUILD_COMMON/TOOLS/SERVER=ON -DLLAMA_BUILD_UI=OFF`,
  `-j2` (earlyoom kills `-j4` on this host). Model:
  `microsoft/BitNet-b1.58-2B-4T-gguf` `ggml-model-i2_s.gguf` (1.13GiB,
  size-verified). Stub `tools/ui/dist` assets — the fork's
  llama-ui-embed requires asset names no published dist ships.
- **Ctx fix (this run)**: deployed unit originally ran `-c 2048` with
  `-np` auto=4 slots. `-c` is PER-SLOT ctx in this fork → stage-1 prompts
  (≤6000 chars ≈ ≤2k tok) + 1024 num_predict overflowed → "Context size
  has been exceeded" + a cgroup-OOM restart mid-screen. Fixed to
  `-c 4096 -np 1` (model's trained context_length; single slot halves KV
  vs 4×2048). Verified: `n_slots=1, n_ctx_slot=4096`.
- **Declared**: `ssot.services.yml` mn01.bitnet-server,
  `ssot.audit.hosts.yml` mn01 expected_services, ansible playbook is the
  convergence path (rollback in unit/playbook comments).

## Smoke (spec item 3)

Endpoint `http://100.106.196.22:11680`, `-t 2`:

| metric | value |
|--------|-------|
| generation | ~8–10.5 tok/s (chat + /completion) |
| prompt ingest | ~38–41 tok/s |
| memory | ~1.6GiB RSS (MemoryMax=3G), load ~3.4 on 4c |
| JSON parse (trivial instruct prompt) | 0/4 — see caveat |

**Caveat — the GGUF is a BASE model.** `general.architecture =
bitnet-b1.58`, chat template is `Human:/BITNETAssistant:` (no system
role, no instruct tuning). Instruction-style prompts produce degenerate
repetition; base-model continuation ("Once upon a time…") is coherent.
The load warning "missing pre-tokenizer type → default" is benign for
this llama-family BPE (no pretokenizer required); a `llama-bpe`-patched
GGUF variant exists on mn01 (`ggml-model-i2_s-llamabpe.gguf`, produced
by the killed attempt-1 zombie) but is NOT wired — llama-family BPE
doesn't use a pretokenizer.

## Screen (spec item 4) — PARTIAL, gate decisively failed

`stage1_screen.py --backend openai` — NEW backend added this run
(`openai_generate()` in run_eval.py: no-auth `/v1/chat/completions`,
same retry policy as litellm minus bearer key; `--openai` /
`NESTCODE_OPENAI`, default `http://100.106.196.22:11680`).

Command:

```
cd evals/nestcode && python3 stage1_screen.py --backend openai \
  --openai http://100.106.196.22:11680 --models bitnet-b1.58 \
  --templates pc,pct --corpus rust-tasks.jsonl \
  --out results-stage1-screen-bitnet-b1.58.jsonl
```

### Results — 9/22 calls completed (pc arm, 9 of 11 tasks), then STOPPED

| template | parse_ok | rate | latency mean/med/max (s) | notes |
|----------|----------|------|--------------------------|-------|
| pc       | 0/9      | 0%   | 176 / 151 / 391          | every call hit the 1024-token cap — model never emits parseable JSON, rambles to max_tokens |
| pct      | —        | —    | —                        | not run (see stop reason) |
| **all**  | **0/9**  | **0%** | —                      | transport: 0 errors, all 9 rows completed |

Artifact: `evals/nestcode/results-stage1-screen-bitnet-b1.58.jsonl`
(gitignored data file; canonical copy in this worktree). The ctx-2048
partial run was archived as `results-stage1-screen-bitnet-b1.58.ctx2048-partial.jsonl`
(1 row, pre-fix).

**Stop reason (documented deferral of remaining 13 calls):** mn01 is
7.1GiB RAM / NO swap and already ~5.8GiB used (mn-ha-dev, localsearch,
netdata, gnome…). Sustained inference thrashes the 1.13GiB mmap'd model
(tg decayed 8.4 → ~0.5 tok/s) and the unit was SIGKILLed twice
(cgroup/earlyoom pressure; peak 1.9GiB, MemoryMax=3G). At ~0.5–2 tok/s
effective the remaining calls would take hours and keep pressuring the
dispatch-runner host. 0/9 is already far below the ~80% parse gate —
the remaining calls cannot change the verdict, so the screen was
stopped rather than burn the host.

### Verdict vs gate

Gate for the pc-arm eval: **stage1 parse_ok >= ~80%**. bitnet-b1.58
scored **0%** — worst on the board, below llama3.2:3b's floor (~8–18%).
**GATE FAILED — no eval arm run.** Root cause is structural, not
prompt-side: the HF GGUF is the **base** (non-instruct) BitNet
checkpoint — it has no instruction tuning, its chat template is
`Human:/BITNETAssistant:`, and it cannot be expected to emit schema'd
JSON. A BitNet *instruct/finetuned* GGUF (community merges exist) would
be the only way this infra earns a re-screen; at ~8–10 tok/s idle /
<1 tok/s under mn01 memory pressure it is also the slowest candidate
by ~20x vs the ollama fleet.

## Verdict

**INFRA: delivered and declared** — ansible-managed user unit live on
mn01, OpenAI-compatible, smoke-verified, survives reboot (linger).
**MODEL: rejected for nestcode stage-1** — 0/9 parse_ok, base-model
limitation + host memory saturation. Keep the unit only if a
BitNet-instruct GGUF appears; otherwise rollback is one command (in
ssot.services.yml / playbook header). The `--backend openai` adapter
remains useful for any future tailnet-local OpenAI-compatible endpoint.

## Leaderboard addendum

| model | backend | parse_ok | notes |
|-------|---------|----------|-------|
| gemini-3.5-flash-lite-free | litellm | 22/22 (100%) | hosted frontier-lite |
| or-free-gemma31b | litellm | 19/22 (86%) | clears gate |
| hermes3:8b | ollama/omen | ~64% (pc only, partial) | below gate |
| qwen2.5-coder:7b | ollama/omen | 13/22 (59%) | code-tuning did NOT fix JSON |
| llama3.2:3b | ollama/omen | ~2/11 (8–18%) | floor |
| **bitnet-b1.58-2B-4T** | **openai/mn01** | **0/9 (0%)** | **base model — cannot emit stage-1 JSON; host thrash under sustained load** |
