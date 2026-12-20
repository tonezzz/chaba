# Dispatch outcome — prod-rerank-async-wire-memory-search-den-143170 spec-gap remainder

Executed the two uncovered spec items for real: the omen GPU leg is
live and the async-refine path is verified end-to-end on the `ada-dev`
lab lane (tony-omen :8005).

## (1) Serving leg — DONE

Ran `ansible/playbooks/tony-omen-rerank-gpu.yml --limit tony-omen
-e rerank_gpu_approved=true -e card_id=prod-rerank-async-wire-...`:

- Removed the `CUDA_VISIBLE_DEVICES=-1` drop-in (backup at
  `~/.local/share/chaba-backups/tony-omen-rerank-gpu/<ts>/override.conf`
  on omen; rollback = recreate it + daemon-reload + restart).
- `bge-rerank.service` restarted after omen's `chaba-repo-sync` landed
  `RERANK_DTYPE` (fp16-on-cuda) — required: fp32 v2-m3 would not fit
  beside the llama pins.
- `/health` → `{"device": "cuda", "served": N}`; nvidia-smi
  3493/4096 MiB used (~1.2 GiB fp16 rerank + ~2.3 GiB llama pins —
  matches the bench's 3.7 GB peak).
- Auth unchanged: unauthenticated `POST /rerank` → 401.
- Playbook bug fixed in this commit: `nvidia-smi --query-gpu` args were
  split so `memory.total` was rejected (rc=2) — cosmetic verify-task
  failure after the health assert had already passed.

## (4) Lab verify — DONE on ada-dev

idc02 `ada-lab` was tried first and reverted: its lab mddb (:11024)
is not listening and the bank registry assigns zero banks to
`ADA_INSTANCE_ID=lab`, so the rerank path cannot fire there. `ada-dev`
(tony-omen, the declared dev/lab lane) is the correct target.

Applied Drop 28 to `~/CascadeProjects/ada-voice` on omen (uncommitted
working tree, @ c6bb041 — same pattern the integrations/ drops use),
added `ADA_RERANK_REFINE_ENABLED=1`, `ADA_RERANK_URL`,
`ADA_RERANK_TOKEN` (= existing `ADA_BGE_SHADOW_RERANK_TOKEN`) to
`ada-dev.env`, restarted `ada-dev.service`.

Replay results (journal + API):

- `ada_memory_search("gesture pointer cursor YOLO bounding boxes")`
  → dense hit in ~240 ms (unchanged voice-path latency); background
  `rerank_refine status=ok pool=1 served=1 total_ms=686` on GPU.
- Repeat query → refined hit served: `rerank_score=2.5137`,
  `banks_ms=0` in the timing log (no dense bank fetch), `/v1/add`
  use-record replayed.
- Failure path: `ADA_RERANK_URL` → dead port + restart → identical
  dense hits (~90 ms, no `rerank_score`), journal
  `rerank_refine status=error error_type=ConnectError` — silent,
  non-blocking. Env restored; `status=ok total_ms=279` after.
- Pool depth note: `dev-scratch` currently holds 1 doc, so pool=1 —
  the deep-pool (d30) path is covered by the unit tests + bench, not
  by live data on this lane.

## Caveat found (follow-up filed)

`tool_runner.ada_memory_search` does not propagate the top-level
`reranked`/`refined_age_s` markers from `memory_ops` — refined hits
surface only via per-hit `rerank_score` and the `banks_ms=0` timing
signature. Cosmetic (model never needed the flag), filed as a
follow-up card.

## Remaining for prod (not this card)

Merge Drop 28 into ada-voice `main`, `deploy-ada.sh` (idc02 staging →
idc03 prod), set `ADA_RERANK_*` env on prod units. Until then prod is
unaffected: refine is env-gated off by default.

## Files changed (this worktree)

- `ansible/playbooks/tony-omen-rerank-gpu.yml` — nvidia-smi argv fix.
- `docs/kb/async-rerank-memory-search.md` — lab verification record.
- `docs/ssot/jobs/voice/2026-12-20-async-rerank-memory-search.yml` —
  status → lab-verified + `lab_verification_2026-12-20` block.
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — bge-rerank note:
  GPU restored.
- `integrations/ada-voice/README.md` — Drop 28 status → LAB-VERIFIED.
- `dispatch-outcome-25691220-105650-remainder-of-prod-rerank-async.md`.

## Host state left behind

- tony-omen: `bge-rerank.service` on GPU (intended); `ada-dev.service`
  running Drop 28 uncommitted + `ADA_RERANK_*` env (lab lane — keep
  for continued verification; revert = `git checkout
  backend/memory_ops.py && rm backend/rerank_refine.py
  tests/test_rerank_refine.py` + strip env lines + restart).
- idc02 `ada-lab`: exploratory drop fully reverted (checkout clean,
  env restored, service restarted).

spec_coverage:
  - item: "(1) Serving leg: lift GPU for dedicated instance or second GPU-enabled unit; v2-m3 fp16 ~2.3GB fits 4GB GTX1650 alongside llama pins; keep RERANK_AUTH_TOKEN auth"
    status: done
    note: "Chose lift-GPU on the existing dedicated unit — tony-omen-rerank-gpu.yml executed for real 2026-12-20: drop-in removed+backed up, /health device=cuda, 3493/4096MiB VRAM, unauth POST /rerank=401. RERANK_DTYPE fp16 landed via omen repo-sync first."
  - item: "(4) Verify on mn-ha-dev or lab before prod: replay real queries, confirm refined lands + dense untouched on rerank failure"
    status: done
    note: "Verified on ada-dev lab lane (mn-ha-dev is an HA instance, not an ada backend — ada-dev is the declared lab lane): refined hit served with rerank_score + banks_ms=0; dead-endpoint run returned identical dense hits with status=error ConnectError. Evidence in docs/kb/async-rerank-memory-search.md §Lab verification + jobs yml lab_verification_2026-12-20."

lessons:
  - "mn-ha-dev is a Home Assistant instance, not an ada backend — the ada lab lane is ada-dev.service on tony-omen :8005 (ssot.services.yml); idc02 ada-lab has no live mddb (:11024 dead) and zero banks for instance=lab."
  - "ADA_INSTANCE_ID gates bank visibility: registry banks assign per-instance; instance=lab/dev resolve different sets — check banks=N in 'memory_search timing' journal line before assuming the path is dead."
  - "systemd --query-gpu argv lists must comma-join inside ONE arg — splitting '--query-gpu=memory.used,memory.total' across argv items makes nvidia-smi reject the extra words (rc=2)."
  - "tool_runner.ada_memory_search reshapes memory_ops results — top-level flags like reranked/refined_age_s are dropped; per-hit fields (rerank_score) and timing-log signatures (banks_ms=0) are the observable proof of a cache-served refine."
  - "Env-file secret reuse across features on the same host avoids cross-host credential copies: ADA_RERANK_TOKEN was set from the existing ADA_BGE_SHADOW_RERANK_TOKEN value on each host without printing it."
