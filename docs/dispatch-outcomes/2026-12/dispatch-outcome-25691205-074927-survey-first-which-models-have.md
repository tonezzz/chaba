# Dispatch outcome — omen-ollama-model-zoo-dedupe (OPS-1751)

## What was found

**The dedupe was already executed before this dispatch ran.** At
2026-12-05 07:46:22 +07, eleven `DELETE /api/delete` calls hit tony-omen
ollama from 127.0.0.1 — ~3 min before this session started, ~17 min
after a (truncated) "devin" survey comment landed on the card at 07:29.
Actor unconfirmed: no devin-dispatch task dir on any fleet host
(tony-dell/idc03/idc02/con01/mn01/tony-omen/tony-macbook) references
this card except this session, and no Devin CLI log on tony-dell/omen
matches. The pattern was careful: every deleted model's `ollama show`
JSON (full Modelfile) was dumped first to
`tony-omen:~/ollama-model-backup-2026-12-05/` — everything is
recreatable (`ollama create` + re-pull blobs).

**Post-state (verified live):** 8 models / 13.9GB, down from 19 /
~60GB — ~46GB freed.

## Consumer survey result (the spec's actual ask)

| consumer | model needed | status |
|---|---|---|
| litellm `ollama-llama3.2` (chain tail) | llama3.2:3b | present |
| litellm `ollama-moondream` (vision) | moondream | present |
| embed-pool-shim :11436 (mddb lane) | bge-m3, nomic-embed-text | both present |
| voice-miniapp (omen) | hermes3:8b | present |
| model-bench weekly | qwen3:0.6b, llama3.2:1b, llama3.2:3b | all present |
| gpu-llama-worker :8008 (gpu-queue) | phi3:latest OK; **qwen2.5:7b DELETED** | broken alias |
| gh-radar daily 07:20 | **qwen3:8b DELETED** | graceful degrade |

Stale premises corrected: mcp-llama was **retired to LiteLLM
2026-10-31** (OPS-0890) — phi3-gguf had no live consumer anywhere;
open-jev services use local torch dirs, not ollama.

## Breakage found + repo-side fixes prepared (branch `dispatch/25691205-074927-survey-first-which-models-have`, commit 7a5bb72f270, NOT pushed)

1. `ssot.jobs.yml` gh-radar `OLLAMA_MODEL` qwen3:8b → **llama3.2:3b** +
   regenerated `systemd/generated/tony_omen/gh-radar.service`
   (render-jobs --check clean).
2. `ansible/files/gpu-llama-worker.py` alias `qwen2.5:7b-instruct` →
   **llama3.2:3b** (repo file md5-identical to live `~/.local/bin/`).
3. `ssot.ollama-models.yml` tony-omen now declares the verified
   8-model keep-set with roles (was: 4 models incl. now-missing
   qwen3:8b → would have flagged converge drift + re-pulled ~5GB).
4. Doc drift cleaned: `ssot.services.yml` (idc03 + tony-omen ollama
   entries), `ssot.health.home.gpu.yml` (de-phi3-gguf'd recovery),
   `docs/kb/ollama-tune.md` fleet map.
5. Trail doc: `docs/ssot/jobs/infrastructure/2026-12-05-omen-ollama-model-zoo-dedupe.yml`.

## Result / how to verify

- `curl -s http://100.75.102.88:11434/api/tags` → 8 models listed above.
- `ssh tony-omen 'ls ~/ollama-model-backup-2026-12-05/'` → 11 Modelfile
  JSONs (restore path if needed).
- `git show 7a5bb72f270 --stat` on this branch.
- gpu-queue lane was already idle (last job 2026-12-04; yomi-process on
  omen failed since Dec-03) — no live outage, but the next
  yomi_summary job would have failed without the alias fix.

## Awaiting Tony (board request `zoo-already-deduped-at-07-46-...-888f30`)

- Confirm the 07:46 deletion was his/approved.
- Approve live apply on omen: copy `gpu-llama-worker.py` + install
  regenerated gh-radar unit (production change — not done).
- Optional: delete phi3:latest spare (2.2GB) — needs alias retarget first.

lessons:
- [omen-ollama-model-zoo] Card brief facts go stale fast: "19 models/~60GB" and "mcp-llama uses phi3-gguf" were both obsolete at dispatch time — always re-survey live `/api/tags` + check retirement cards before planning deletes.
- [omen-ollama-model-zoo] `ollama show > backup.json` per model before `api/delete` makes dedupe reversible — the 07:46 actor did this right; reuse the pattern.
- [omen-ollama-model-zoo] Model-name aliasing hides consumers: `gpu-llama-worker` maps external names (qwen2.5:7b-instruct, Phi-3-mini-4k-instruct-q4) onto local ollama tags — grep for ALIAS maps, not just model names, when surveying consumers.
- [omen-ollama-model-zoo] gh-radar degrades gracefully on missing ollama model (summarize()→None, digest still renders) — silent quality loss, not an alert; check timers' env model names against `/api/tags` during any model cleanup.
