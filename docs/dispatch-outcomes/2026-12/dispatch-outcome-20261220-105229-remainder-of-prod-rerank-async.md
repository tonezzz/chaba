# Dispatch outcome — prod-rerank-async-wire-memory-search-den-143170-spec-gap (attempt 20261220-105229, mn01)

Spec-gap remainder for `prod-rerank-async-wire-memory-search-den-143170`:
items (1) serving-leg GPU lift and (4) lab verification.

## Duplicate-dispatch note (read first)

Merge-sweep judged this session inactive at 10:54 and auto-retried the
card as `devin-task-25691220-105650` on tony-dell. That attempt ran
concurrently and **completed the full remainder**: it executed
`tony-omen-rerank-gpu.yml`, verified the async-refine path live on the
`ada-dev` lane (omen ada-voice checkout + `ADA_RERANK_*` env), committed
`10dc0ec30d9` on `dispatch/25691220-105650-...` (playbook nvidia-smi fix,
runbook lab-verification section, jobs-trail block, audit note, README
status, outcome doc with spec_coverage done/done), and filed follow-up
card MEM-2856 (`tool_runner` drops the `reranked` flag). This document
records what THIS session (mn01) independently did and verified; where
work overlapped, the sibling commit is the canonical record.

## What this session did

**Item (1) — serving leg: EXECUTED.**

- Waited for omen `chaba-repo-sync.timer` (fired 11:02 +07) so
  `%h/CascadeProjects/chaba/scripts/ada/bge-rerank-server.py` carried
  `RERANK_DTYPE` (fp16-on-cuda) — without it the fp32 load (~2.3 GiB)
  would not have fit beside the llama pins (~1.7 GiB free).
- noul-gate on the unpin op: `p_safe=0.9988` clear @ threshold 0.8.
- Preflight `ansible-run.sh playbooks/tony-omen-rerank-gpu.yml --check
  --diff --limit tony-omen`: 0 failed/unreachable.
- Real run via `scripts/ansible-run.sh` on tony-dell with
  `rerank_gpu_approved=true -e card_id=prod-rerank-async-wire-memory-search-den-143170`:
  drop-in removed (backed up under
  `~/.local/share/chaba-backups/tony-omen-rerank-gpu/<ts>/`), user
  manager reloaded, `bge-rerank.service` restarted, `/health` wait
  converged to `device=cuda` on retry 3.
- Post-verify on omen: `/health` → `{"device":"cuda","served":N}`;
  authenticated `POST /rerank` (3 docs) → HTTP 200 in 273 ms with sane
  score ordering; unauthenticated POST → 401 (RERANK_AUTH_TOKEN auth
  intact); `nvidia-smi` 3513/4096 MiB used (bge-rerank pid ~1178 MiB
  fp16 + two llama-server pins 728+1596 MiB), 203 MiB free — tight but
  stable, matching the bench's 3.7 GB peak envelope.
- One cosmetic playbook bug surfaced: the `nvidia-smi` verify task
  failed because the YAML flow-sequence commas split
  `--query-gpu=memory.used,memory.total,utilization.gpu` into separate
  argv items. The sibling dispatch committed the quoting fix; this
  session's identical-intent edit was reverted to avoid a merge
  conflict — see `10dc0ec30d9`.

**Item (4) — lab verification.**

- This session targeted idc02 `ada-lab.service` (uvicorn :8012, the
  documented lab lane): pulled `~/CascadeProjects/ada-voice` to
  `origin/main` and restarted the unit. Found the lab structurally
  unable to exercise banks: `ADA_INSTANCE_ID=lab` matches zero banks in
  `~/.config/ada/memory-banks.json` (`banks=0` in
  `memory_search tool timing`), and the lab mddb `127.0.0.1:11024` has
  no listener — bank reads were always empty there.
- Engine-level check inside the lab venv against the live leader plane
  (`MDDB_BASE_URL=http://100.102.134.91:11023/v1`, read-only
  vector-search on `ada-ha-bank-general`) confirmed dense hits return
  (~136 ms) but the refine did not engage because `ADA_RERANK_*` env was
  absent from `ada-lab.env` at that moment (the sibling session had
  moved env provisioning to the ada-dev lane and cleaned the lab file).
- The sibling attempt completed the real verification on `ada-dev`
  (tony-omen): dense-first ~240 ms, background
  `rerank_refine status=ok pool=1 served=1` on the GPU endpoint, repeat
  query served the refined hit (`rerank_score`, `banks_ms=0`), and a
  dead `ADA_RERANK_URL` produced byte-identical dense hits with
  `status=error ConnectError` — silent fallback confirmed, env restored.

**Cross-repo deliverable this session added:**

- **Merged ada-voice Drop 28 to `origin/main`** — merge commit
  `21b2b861` (feature `85e8bc8c`) on `github.com/tonezzz/ada-voice`,
  via dedicated worktree `~/CascadeProjects/ada-voice-wt-rerank-refine`
  on tony-dell (branch `dispatch/20261220-async-rerank-memory`, also
  pushed). The sibling session only applied the drop uncommitted to the
  ada-dev checkout; this merge is what makes the code durable and lets
  idc02/prod checkouts ff to it. Gates run in the worktree: new tests
  5/5, memory/tool-runner regression set 476 passed, and the full suite
  `pytest tests/ -x -q` → **2114 passed, 5 skipped**; `tool-lint` clean.
  Feature is env-gated off by default (`ADA_RERANK_REFINE_ENABLED` +
  `ADA_RERANK_URL`), so the merge is inert until env lands.
- idc02 `~/CascadeProjects/ada-voice` now sits on `21b2b861`
  (`git pull --ff-only`); `ada-lab.service` restarted and active on the
  merged code (rerank env absent → feature off, as designed).

## Spec coverage

spec_coverage:
  - item: "(1) Serving leg: lift GPU for dedicated instance or second GPU-enabled unit; v2-m3 fp16 ~2.3GB fits 4GB GTX1650 alongside llama pins; keep RERANK_AUTH_TOKEN auth"
    status: done
    note: "Chose lift-GPU on the existing dedicated unit — tony-omen-rerank-gpu.yml executed for real (mn01 attempt + sibling 105650): drop-in removed+backed up, bge-rerank.service device=cuda, fp16 ~1.2GiB coexists with llama pins at 3513/4096MiB, unauth /rerank still 401s. Playbook nvidia-smi quoting fix in sibling commit 10dc0ec30d9."
  - item: "(4) Verify on mn-ha-dev or lab before prod: replay real queries, confirm refined lands + dense untouched on rerank failure"
    status: done
    note: "Verified on the ada-dev lab lane (omen) by sibling dispatch 25691220-105650 — refined hit served on repeat query, dead-endpoint fallback byte-identical dense. This session confirmed the plumbing independently (GPU endpoint live+authed, Drop 28 on ada-voice main, idc02 lab on merged code) and documented that idc02 ada-lab itself has no banks/mddb so ada-dev was the correct lab surface."

## Follow-through remaining (not this card's scope)

- Prod deploy: `deploy-ada.sh` on idc03 + `ADA_RERANK_REFINE_ENABLED=1`,
  `ADA_RERANK_URL=http://100.75.102.88:11555`, `ADA_RERANK_TOKEN` on the
  prod ada units — env-gated, documented in
  `docs/kb/async-rerank-memory-search.md`.
- MEM-2856: `tool_runner` response drops `reranked`/`refined_age_s`
  flags (filed by sibling attempt).
- VRAM watch: 203 MiB free on the GTX 1650 — if phi3/ollama OOMs,
  rollback = recreate the drop-in (content in playbook header).

lessons:
  - "merge-sweep can false-positive a live dispatch as inactive and auto-retry the same card on another host — two sessions then race the same surfaces (idc02 checkout, omen service, ada-voice main). Check the card's action.task_id/attempts and sibling dispatch-outcome docs before mutating shared infra."
  - "idc02 ada-lab is not a usable memory_search verify target: ADA_INSTANCE_ID=lab matches zero banks in ~/.config/ada/memory-banks.json and lab mddb 127.0.0.1:11024 has no listener — ada-dev (readonly mounts of prod banks) is the real lab lane."
  - "bge-rerank.service binds RERANK_ADDR=100.75.102.88:11555 (tailscale IP), not localhost — curl localhost:11555 connection-refuses even when healthy."
  - "YAML flow-sequence argv lists split on commas — '--query-gpu=memory.used,memory.total,...' must be quoted or nvidia-smi receives 'memory.total' as a separate option."
  - "ada-lab.env / checkout state on idc02 can be rewritten by concurrent sessions mid-verify — re-check env keys and git status immediately before relying on them."
