# Dispatch outcome — prod-rerank-async-wire-memory-search-den-143170

Async-refine rerank for `memory_search` implemented and staged. The bench
(`docs/reports/embed-rerank-bench-2026-12-20.md`, DECISION=ADOPT-ASYNC,
v2-m3 depth 30) is now wired end-to-end as repo artifacts; live deploy
steps are documented follow-through requiring approval.

## What changed (commit 8eaaef3a515 on dispatch/25691220-102108-...)

**ada-voice side — staged as Drop 28** (`integrations/ada-voice/`, the
repo's established drop pattern; the real edit point is
`tonezzz/ada-voice`, applied on merge):

- `backend/rerank_refine.py` (new, full-file drop): background refine
  engine. `schedule()` queues a bounded asyncio task
  (`ADA_RERANK_MAX_INFLIGHT=1` semaphore — GPU shared with llama pins,
  queue cap 8) that re-fetches a deep dense pool (~`ADA_RERANK_DEPTH=30`
  merged; per-bank fetch sized so single-bank searches still reach it,
  ops-routed collections skipped), POSTs `{query, docs[]}` to
  `ADA_RERANK_URL/rerank` with bearer auth, and caches refined top-k hits
  for `ADA_RERANK_TTL_S=900`s keyed by
  sha1(norm-query + bank-set + person_entity + instance) — person-scoped
  banks cannot cross-serve.
- `backend/memory_ops.rerank-refine.patch`: both `memory_search` branches
  (bank='all'/comma fan-out and single-bank) check the cache pre-fetch
  and serve `{reranked: true, refined_age_s}` on a hit; on a miss the
  dense path runs byte-identical and queues a refine beside
  `_schedule_bge_shadow`. `record_use_bg` replayed for refined docs.
  Gated by `ADA_RERANK_REFINE_ENABLED=1` + `ADA_RERANK_URL` — off by
  default.
- `tests/test_rerank_refine.py` (new): 5 tests — disabled default,
  refined serve on repeat/normalized query, rerank failure leaves dense
  untouched, person-scope cache isolation, TTL expiry fallback.
- README Drop 28 entry documents install, env, prerequisites.

**Swap mechanism (spec required a pick + documentation): cached-result
swap**, not follow-up turn injection — tool path is stateless per call,
injection needs provider plumbing + unsolicited-speech risk, and the
cache benefits voice/REST/ada-ocb at zero critical-path cost. Known
limitation (paraphrase misses) + embedding-similarity follow-up noted in
`docs/kb/async-rerank-memory-search.md`.

**Chaba side:**

- `scripts/ada/bge-rerank-server.py`: `RERANK_DTYPE` env — auto = fp16 on
  cuda / fp32 on cpu. fp16 ~1.2 GiB is what lets v2-m3 coexist with the
  llama pins on the 4 GB GTX 1650 (bench peaked 3.7 GB).
- `ansible/playbooks/tony-omen-rerank-gpu.yml`: approval-gated inverse of
  `archive/tony-omen-gpu-rebalance.yml` — removes the
  `CUDA_VISIBLE_DEVICES=-1` drop-in, restarts `bge-rerank.service`,
  asserts `/health device=cuda`, prints VRAM + rollback. `--syntax-check`
  and ansible-lint clean.
- `docs/kb/async-rerank-memory-search.md`: runbook (architecture, decision,
  env, verify steps).
- `docs/ssot/jobs/voice/2026-12-20-async-rerank-memory-search.yml`: trail.
- `docs/ssot/infrastructure/ssot.audit.hosts.yml`: bge-rerank note records
  CPU-pin history + pending GPU restore.
- `integrations/ada-voice/README.md`: Drop 28 entry.

## Verification done

- ada-voice scratch clone @ `f23ebd63` (= origin/main): patch
  `git apply --check` clean; `pytest tests/test_rerank_refine.py` 5/5;
  `test_bge_memory_shadow` + `test_tool_runner` 311 passed; memory suite
  (banks/recall_extras/pending) 149 passed; `scripts/tool-lint.py` clean.
- `bge-rerank-server.py` py_compile clean; playbook syntax-check clean;
  both touched YAML files parse; pre-commit gates (ansible-lint, SSOT
  validate/optimize) passed.

## Follow-through (needs approval / deploy — not done in dispatch)

1. `ansible-playbook playbooks/tony-omen-rerank-gpu.yml --limit tony-omen
   -e rerank_gpu_approved=true -e card_id=prod-rerank-async-wire-...`
   → `/health device=cuda`; watch phi3/ollama for VRAM OOM (rollback =
   recreate drop-in, content in playbook header).
2. Apply Drop 28 to ada-voice `main`, `deploy-ada.sh` (idc02 staging →
   idc03 prod), set `ADA_RERANK_REFINE_ENABLED=1`, `ADA_RERANK_URL`,
   `ADA_RERANK_TOKEN` (= omen `RERANK_AUTH_TOKEN`).
3. Verify per runbook: replay real `memory_search` queries on mn-ha-dev/
   lab; confirm `reranked: true` lands and dead-endpoint fallback is
   silent (dense byte-identical).

spec_coverage:
  - item: "(1) Serving leg: lift GPU for dedicated instance or second GPU-enabled unit; v2-m3 fp16 ~2.3GB fits 4GB GTX1650 alongside llama pins; keep RERANK_AUTH_TOKEN auth"
    status: partial
    note: "Chose lift-GPU on existing dedicated unit — tony-omen-rerank-gpu.yml removes the CPU drop-in + asserts device=cuda (committed, not executed — host change needs approval). fp16 dtype support added to bge-rerank-server.py (auto fp16-on-cuda). Auth untouched."
  - item: "(2) Wire path: memory_search returns dense top-10 immediately; background rerank over dense pool[:30]; store refined ranking TTL ~15min keyed by query+bank-set; serve on next turn/refresh; pick + document swap mechanism"
    status: done
    note: "Drop 28 staged: rerank_refine.py depth-30 pool, 900s TTL cache keyed by query+bank-set+person+instance, cached-result swap documented (runbook + README). Dense path byte-identical; gated off by default env."
  - item: "(3) Robustness: rerank timeout/error -> dense fallback silently; queue/throttle rerank jobs; never block voice path"
    status: done
    note: "MAX_INFLIGHT=1 semaphore + queue cap 8 + 35s timeout; all failures log one line and store nothing; schedule is fire-and-forget beside existing shadow; covered by failure/TTL/isolation tests."
  - item: "(4) Verify on mn-ha-dev or lab before prod: replay real queries, confirm refined lands + dense untouched on rerank failure"
    status: not-done
    note: "Requires deploy (playbook run + ada-voice merge + env) — all gated on approval; verify steps written into docs/kb/async-rerank-memory-search.md §Verify and README prerequisites. Offline verification: 5/5 new tests incl. failure-fallback, 460 regression tests green."
  - item: "DO NOT implement sync rerank"
    status: done
    note: "No sync path added — refine is strictly fire-and-forget post-result."

lessons:
  - "ada-voice changes from chaba dispatches ship as integrations/ada-voice drops (new files verbatim, edits as .patch) — never edit the live ~/CascadeProjects/ada-voice checkout from a chaba worktree."
  - "bge-rerank.service on omen is CPU-forced by a systemd drop-in (CUDA_VISIBLE_DEVICES=-1) written by ansible/playbooks/archive/tony-omen-gpu-rebalance.yml — check /health device before assuming GPU."
  - "Module-level env constants in ada-voice backend freeze at import — read tunables via functions (tests patch.dict os.environ per-test)."
  - "YAML plain scalars break on continuation lines starting with ~ — use >- folded style for long note fields in ssot.audit.hosts.yml."
