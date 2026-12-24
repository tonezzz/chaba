# Dispatch outcome — tei-cuda-leg-vram-budget (attempt 2: merge-conflict resolution)

Card: `tei-cuda-leg-vram-budget` (SYS-2041, follow-up to SYS-2038).
Session: `20261209-183234-context-sys-2038-deployed-tei-` on mn01.

## What this session was for

Attempt 1 (dispatch `25691208-200929`, tony-dell, 2026-12-08) finished all
three work items and reported DONE — but its branch failed auto-merge:
`CONFLICT (directory rename split)` on `ansible/files/con01/containers`.
Tony answered the merge-conflict request: **"resolve — let devin resolve
the conflict and land it ★"**. This session did exactly that. No new
bench work — attempt 1's numbers stand.

## Root cause of the conflict

OPS-2071 (`ad97c9a5`, "quadlets: single canonical = stacks/, delete
ansible/files mirror") landed on master at 21:04 *while* attempt 1 was
still running (20:09–22:18). It moved every quadlet canonical from
`ansible/files/<host>/containers/` to `stacks/<host>/<svc>/` **and
refreshed all stacks files from live** — snapshotting attempt-1's
in-flight live quadlets mid-session. The dispatch branch then added its
new TEI quadlets at the deleted legacy paths → git could not pick a
rename destination → merge aborted.

## Resolution (commit `2f4dfebc897`)

All 6 legacy-path adds relocated into `stacks/`; content union-merged
against master's OPS-2071 snapshot:

| file | resolution |
|---|---|
| con01 `tei-rerank-{bge,gte}` | master's stacks copies already identical to the branch's (live snapshot caught final state) — legacy adds dropped, zero content change |
| omen `tei-embed-bge-m3` | master + `TimeoutStartSec=1200` |
| omen `tei-rerank-{bge,gte}` | master + `--max-batch-tokens 8192` + `TimeoutStartSec=1200` |
| omen `tei-embed-bge-m3-cuda` | **union of both sides' Dec-8 learnings** — master's `AddDevice=nvidia.com/gpu=all` (CDI; ambient containers.conf device list is NOT applied to quadlets) + branch's `--dtype float16 --max-batch-tokens 4096` (fp32 OOMs the 4 GB card) + `TimeoutStartSec=1200`. Neither repo copy was complete; the union matches the report's verified live config |
| `tony-omen-user-services.yml` | auto-merged — stacks/ repoint + VRAM-budget tasks (10-keepalive retire, `ollama-warm-bge.timer`, containers.conf/CDI codify); stale header comment repointed to stacks/ |
| `ssot.audit.hosts.yml` new entries | two note strings repointed `ansible/files/*/containers/` → `stacks/…/` |

Everything else from attempt 1 merged clean: `ollama-tune.yml` (omen
KEEP_ALIVE -1→15m), `ollama-warm-bge.sh` (request-level `keep_alive:-1`),
`10-keepalive.conf` retirement, VRAM-budget block in `ssot.gpu.yml`,
per-model keep_alive hints in `ssot.ollama-models.yml`, eval reports +
bench scripts + attempt-1's outcome doc.

## Result

Branch `dispatch/20261209-183234-context-sys-2038-deployed-tei-` now
contains `origin/master` (358c4ca) + merge `2f4dfebc897` — merge-sweep
can fast-forward land it; the legacy `ansible/files/*/containers/` dirs
stay absent (OPS-2071 resurrection guard satisfied). No push performed —
dispatcher pushes at close.

## Card verdicts carried forward (attempt 1, unchanged)

- **ITEM 1** TEI-CUDA: parity PASS (min-cosine 0.999545, n=420 incl. Thai)
  but ~2× slower than resident ollama-GPU → **NO pool admission**.
- **ITEM 2** VRAM budget codified (gated apply pending maintenance window).
- **ITEM 3** moondream-on-GPU: 309 s cold contended → **no ADA_VISION
  flip**; re-measure after ITEM 2 apply lands.

Full numbers: `docs/reports/tei-eval-cuda-2026-12-08.md` (+ companion
`tei-eval-2026-12-07.md`), attempt-1 outcome:
`dispatch-outcome-25691208-200929-context-sys-2038-deployed-tei-.md`.

## Verify

- `git log --oneline origin/master..HEAD` → merge `2f4dfebc897`
- `git ls-files | grep 'ansible/files/.*/containers/'` → empty
- `grep -n 'AddDevice\|float16\|max-batch-tokens\|TimeoutStartSec'
  stacks/tony-omen/tei-embed-bge-m3-cuda/tei-embed-bge-m3-cuda.container`
  → all present
- SSOT pre-commit validation passed at commit time.

lessons:
- OPS-2071-style "snapshot canonicals from live" commits can capture an
  in-flight dispatch's mid-debug state — check timestamps before trusting
  which side of a conflict is newer.
- Directory-rename-split conflicts resolve by relocating the adding
  side's files into the new canonical layout, then union-merging content
  — not by picking one side.
- Neither side of a rename-split may be complete: master's
  tei-embed-bge-m3-cuda had the right GPU plumbing but stale Exec flags;
  the branch had the right flags but stale plumbing. Diff each hunk
  against the session's own report before choosing.
