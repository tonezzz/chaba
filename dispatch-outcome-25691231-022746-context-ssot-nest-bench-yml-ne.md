# Dispatch outcome — nestcode-bitnet-cpp-unit (attempt 2)

Card: `nestcode-bitnet-cpp-unit` · Task: `25691231-022746-context-ssot-nest-bench-yml-ne` · Host: tony-dell · Date: 2026-12-31

## What happened

Attempt 1 (`25691231-020038`) did the heavy lift — wrote
`ansible/playbooks/mn01-bitnet-server.yml` + unit, built bitnet.cpp on
mn01, deployed `bitnet-server.service` (ansible apply rc=0) — but was
swept as zero-commit at 02:01 while its devin process **kept running as
a zombie**. This attempt verified the live state, killed the zombie,
fixed a real ctx bug, added the missing eval adapter, ran the screen,
and committed everything (commit `6aa4bb0f3d9` on
`dispatch/25691231-022746-context-ssot-nest-bench-yml-ne`).

## Delivered

- **Infra (mn01, one host as spec'd)**: `bitnet-server.service` —
  user-scope systemd unit, tailnet-bound
  `http://100.106.196.22:11680`, OpenAI-compatible `/v1/*` +
  `/completion`. bitnet.cpp (microsoft/BitNet @ isHuangXin llama.cpp
  fork), BitNet-b1.58-2B-4T I2_S GGUF (1.13GiB). `MemoryMax=3G
  Nice=10 CPUWeight=50` (preferred OOM victim on a swapless host),
  `Restart=always`, linger on → survives reboot. Ansible-first per
  spec: `scripts/ansible-run.sh playbooks/mn01-bitnet-server.yml
  --limit mn01` is read-only report; apply is gated
  (`-e mn01_bitnet_apply=true -e card_id=…`). idc03 rejected (prod
  host, embedding-only policy, saturated).
- **Bug fixed this run**: unit ran `-c 2048` with `-np` auto=4. `-c`
  is PER-SLOT ctx in this fork → stage-1 prompts + 1024 num_predict
  overflowed ("Context size has been exceeded") and the unit was
  SIGKILLed once mid-screen. Now `-c 4096 -np 1` (model's trained
  ctx; halves KV vs 4 slots). Verified `n_slots=1 n_ctx_slot=4096`.
- **Adapter (spec item 4)**: `stage1_screen.py`/`run_eval.py` gained
  `--backend openai` (`openai_generate()`, no-auth
  `/v1/chat/completions`, `NESTCODE_OPENAI`, default the mn01
  endpoint). stage1_screen expected ollama `/api/generate` or a
  litellm proxy — neither fit a bare llama-server; the openai backend
  IS the shim, no extra service needed.
- **Smoke numbers**: ~8–10.5 tok/s generation, ~38–41 tok/s prompt
  ingest on i5-7400T (`-t 2`); ~1.6GiB RSS idle. JSON-parse on
  trivial instruct prompts: 0/4 (base model — see below).
- **Screen**: `stage1_screen.py --backend openai --models bitnet-b1.58
  --templates pc,pct` → **0/9 parse_ok** (pc arm, 9/11 tasks) then
  STOPPED — every call rammed to the 1024-token cap with no JSON.
  pct arm + last 2 pc tasks not run: mn01 memory thrash (tg decayed
  8.4→~0.5 t/s) + 2 SIGKILLs made remaining calls take hours; 0/9 is
  decisive vs the ~80% gate. Results:
  `evals/nestcode/results-stage1-screen-bitnet-b1.58.jsonl` (gitignored,
  canonical copy in this worktree).
- **Verdict**: GATE FAILED — worst screen on the board (below
  llama3.2:3b's ~8–18% floor). Root cause is structural: the HF GGUF
  is the **base** BitNet checkpoint — `Human:/BITNETAssistant:` chat
  template, no instruct tuning, cannot emit schema'd JSON. Only a
  BitNet-instruct/finetuned GGUF earns a re-screen; at <1 tok/s under
  load it's also ~20x slower than the ollama fleet. Unit stays
  declared+active for that possibility; rollback is one command
  (documented in playbook header + ssot.services.yml).
- **SSOT**: declared in `ssot.services.yml` (mn01.bitnet-server),
  `ssot.audit.hosts.yml` (mn01 expected_services), verdict in
  `ssot.nest-bench.yml` (bitnet-b1.58-cpu → eval'd; nestcode status +
  report list). NOTE: `ssot.jobs.yml` is timers/scheduled-jobs only —
  a long-running service belongs in services.yml + the audit census,
  which is what "or equivalent" in the spec meant.
- **Report**: `evals/nestcode/reports/2026-12-31-bitnet-stage1-screen.md`.
- Card hygiene: `spec_verified=2026-12-31` stamped via /card-set;
  progress + zombie-kill + ctx-fix comms posted.

## How to verify

- `ssh mn01 'systemctl --user status bitnet-server.service'` → active,
  `curl http://100.106.196.22:11680/health` → `{"status":"ok"}`,
  `/v1/models` lists the GGUF.
- `scripts/ansible-run.sh playbooks/mn01-bitnet-server.yml --limit mn01`
  → report shows `unit: enabled / active | health: 200`.
- Screen artifact + report above; leaderboard row added.

## spec_coverage

- item: "Ansible-first: check ansible/ playbooks for inference-unit patterns; follow host-hygiene-rules (declared unit, secrets via ~/.config/secrets/, quadlets-only containers, stated rollback)"
  status: done
  note: "ansible/playbooks/mn01-bitnet-server.yml follows repo playbook conventions (gated apply, card_id traceability, read-only default); declared in ssot.services.yml + ssot.audit.hosts.yml; no secrets needed; native user unit not a container; rollback in playbook header + services.yml"
- item: "Deploy bitnet.cpp CPU server on mn01 and/or idc03 — pick ONE host first (mn01 preferred)"
  status: done
  note: "mn01 chosen (idc03 rejected: prod host + embedding-only policy + saturation); unit active+enabled, linger on"
- item: "Smoke: generate + measure tok/s and JSON-parse reliability on a trivial prompt"
  status: done
  note: "~8-10.5 tok/s gen, ~38-41 tok/s prompt; JSON parse 0/4 trivial instruct prompts (base model)"
- item: "If infra works: wire as ollama- or OpenAI-compatible endpoint and run stage1_screen.py"
  status: done
  note: "--backend openai added; screen ran 9/22 calls → 0/9 parse_ok; remaining calls stopped with documented reason (host memory thrash, decisive signal)"
- item: "Record unit + verdict in ssot.jobs.yml / ssot.nest-bench.yml"
  status: done
  note: "ssot.nest-bench.yml verdict recorded; unit declared in ssot.services.yml + ssot.audit.hosts.yml (jobs.yml is scheduled-jobs only — service equivalent used)"

## lessons

- merge-sweep's "no longer active" verdict does NOT mean the devin process died — attempt-1's CLI ran 50min past its sweep; check `ps aux | grep devin-task-<id>` for zombies before trusting "prior attempt stopped" (this one launched a duplicate screen + restarted the unit mid-run).
- llama-server `-c/--ctx-size` is PER-SLOT in the bitnet fork (n_ctx_slot == -c) and `-np` defaults to auto=4 slots → 4x KV waste; on RAM-tight hosts pass `-np 1`.
- mn01 (7.1GiB, NO swap) cannot sustain a 1.13GiB mmap'd model under load: tg decays 8→0.5 tok/s from page-cache thrash and the unit eats cgroup/earlyoom SIGKILLs — MemoryMax caps RSS but not the thrash; size inference units to <~25% of MemTotal on swapless hosts.
- microsoft/BitNet-b1.58-2B-4T-gguf ships the BASE checkpoint (Human:/BITNETAssistant: template) — instruction/JSON-following evals need an instruct/finetuned GGUF, not this file.
- "missing pre-tokenizer type" load warning is benign for llama-family BPE GGUFs (no pretokenizer required) — don't chase it without a quality A/B.
