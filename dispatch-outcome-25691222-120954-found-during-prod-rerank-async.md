# Dispatch outcome — ada-memory-search-propagate-rerank-flags

## What changed

Shipped as **ada-voice Drop 30** per the `integrations/ada-voice/` drop
pattern (edit → `.patch`, never touching the live ada-voice checkout):

- `integrations/ada-voice/backend/tool_runner.memory.rerank-flags.patch`
  (new) — patches `backend/tool_runner/memory.py` in ada-voice:
  - initializes `reranked = False` / `refined_age_s = None` beside the
    existing `banks_ms = sessions_ms = guest_ms = -1`,
  - captures `res.get("reranked")` / `res.get("refined_age_s")` in the
    banks branch right after `degraded = bool(res.get("degraded"))` —
    the same `res` dict serves both the bank='all'/comma fan-out and
    the single-bank path inside `memory_ops.memory_search`,
  - emits `reranked: true` (+ `refined_age_s` when present) on the
    `ada_memory_search` result dict **only on a refine hit**, so the
    default output shape is unchanged.
- `integrations/ada-voice/README.md` — new `## Drop 30` section with
  root cause, install steps, and verification notes.
- `docs/ssot/jobs/voice/2026-12-22-ada-memory-search-rerank-flags.yml`
  (new) — job-doc trail linking the lab-verify caveat to the fix.

Commit: `b779e45d913` on `dispatch/25691222-120954-found-during-prod-rerank-async`
(1 commit ahead of origin/master; not pushed — dispatch close-out owns
the merge).

## Verification

- Patch generated against ada-voice `origin/main` @ `f4d42243`
  (`backend/tool_runner/memory.py` extracted via `git show`).
- `git apply --check` clean; applied in a scratch tree and the result
  parses (`ast.parse`).
- Confirmed upstream `backend/memory_ops.py` returns
  `reranked: true` + `refined_age_s` on refine-cache hits in both the
  fan-out and single-bank return dicts — the patch reads exactly those
  keys.
- Pre-commit SSOT validation + ssot-optimize gate passed.
- Not run: ada-voice `tool-lint`/`pytest` — those gates run at drop
  install time on the ada-voice worktree (README documents them).

## How to verify / next step

On an ada-voice worktree: `git apply
integrations/ada-voice/backend/tool_runner.memory.rerank-flags.patch`,
run `scripts/tool-lint.py` + `pytest tests/ -x -q`, deploy via
`deploy-ada.sh` (idc02 staging first). After deploy, a refine-cache
hit on `ada_memory_search` should return `reranked: true` /
`refined_age_s` in the tool output.

spec_coverage:
  - item: "capture res.get('reranked')/res.get('refined_age_s') in the banks branch"
    status: done
    note: "tool_runner.memory.rerank-flags.patch — flags read in the banks branch of ada_memory_search; same res covers fan-out + single-bank"
  - item: "include them in the ada_memory_search result dict"
    status: done
    note: "out['reranked']=True + out['refined_age_s'] emitted only on a refine hit; default shape unchanged"
  - item: "Ship as an ada-voice drop via integrations/ada-voice/ per the drop pattern"
    status: done
    note: "Drop 30: .patch file + README section + job doc; live ada-voice checkout untouched"

lessons:
  - "ada-voice upstream moves fast — generate drop patches against `git show origin/main:<path>` after `git fetch`, not the local checkout (dell's ~/CascadeProjects/ada-voice was 23 commits behind)."
  - "memory_ops.memory_search returns reranked/refined_age_s only on refine-cache hits; consumers that reshape `res` must copy flags explicitly or they vanish silently."
