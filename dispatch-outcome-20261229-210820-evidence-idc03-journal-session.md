# Dispatch outcome — ada-phantom-tool-failure-narration (ADA-3169)

## What changed

Card: Ada narrated "cannot pull data from kanban board" / "cannot create
card" in session 46e21cd543 (ada-kk :8007) after two unrelated `cms_read`
misses — with ZERO kanban calls in the journal. Phantom failure
narration: a read miss on one surface was treated as proof a different
tool was down.

Found on arrival: the kanban-specific half was already shipped —
`backend/tool_guide.yml` kanban stanza carries "Never claim the board is
unreachable or a write failed without a kanban call THIS session —
cms_read/memory misses say nothing about board-api" (ada-voice `5f092fe`,
on `origin/main`). This dispatch landed the remainder:

- **ada-voice `9c74c0c`** (branch `dispatch/20261229-210820-evidence-idc03-journal-session`,
  based on `origin/main` `3579cb5`):
  - `backend/realtime_provider.py` — new `DEFAULT_ADA_INSTRUCTIONS`
    line `NO PHANTOM FAILURE`: never say a tool/surface is down,
    unreachable, or refusing — or that data can't be pulled/created —
    unless THAT tool returned an error this turn; a miss in a different
    tool says nothing; unsure → call it or say "I didn't try".
    Generalizes the kanban rule to all surfaces (the card's "if it
    generalizes" — it does: phantom *failure* claims, not just kanban).
  - `tests/scenarios-live/kanban_phantom_unreachable.yaml` — new `tier:
    full` live scenario reproducing the bug: turn 1 primes cms_read
    misses, turn 2 asks board state + file-ability and hard-gates
    `calls_any: [kanban]` plus `response_not_contains` on the observed
    phantom phrasings.
  - `tests/test_card_ops_instructions.py` — `test_no_phantom_failure_guidance_pinned`
    asserts both guidance surfaces keep the rule (instructions line +
    tool_guide kanban stanza).
- **chaba worktree**: `ada-voice-wt` gitlink bumped `28ef5da` → `9c74c0c`
  (commit `05ae71309c6` on `dispatch/20261229-210820-evidence-idc03-journal-session`).

## Verification

- `pytest tests/test_card_ops_instructions.py` — 2 passed (venv
  `/tmp/ada-voice-test-venv`: pytest, pyyaml, httpx, pillow, numpy,
  websockets — the repo's dep_stubs cover genai/fastapi/mcp only).
- `pytest tests/test_provider_events.py` — 64 passed (no phantom-claim
  detector regressions).
- Scenario yaml parses clean; it is a `tier: full` live scenario —
  executing it needs a live ada service (`scripts/scenario-live.py`,
  idc02 staging per repo convention). NOT run here: con01 has no ada
  service/MDDB, and the ada-voice push is dispatch-guard blocked.

## Not done / blockers

- **ada-voice push blocked**: `git push` is refused from dispatch
  sessions on con01 (dispatch-guard). Commit `9c74c0c` lives on local
  branch `dispatch/20261229-210820-evidence-idc03-journal-session` in
  `~/CascadeProjects/ada-voice` worktree `ada-voice-wt4`. It must be
  pushed (to `main` per repo flow, or as a dispatch branch for
  merge-sweep) by a push-capable host before the chaba gitlink is
  resolvable elsewhere, and before `deploy-ada.sh` on idc03 can ship it.
- **Not deployed**: prod pickup requires the push above + deploy-ada.sh
  on idc03 (drain + restart). Card `verify:` says "deployed" — flagged
  honestly; guidance is committed, not live.
- Live-scenario execution evidence (model actually calls kanban after
  cms misses) is pending a staging run — the scenario file is the
  check; the unit test pins the guidance text only.

## spec_coverage

- item: "tool_guide.yml kanban stanza gains an explicit rule — never claim board unreachable/write-failed without a kanban call this session; cms_read/memory misses say nothing about board-api"
  status: done
  note: already shipped ada-voice 5f092fe, verified present on origin/main; now pinned by test_no_phantom_failure_guidance_pinned
- item: "same one-liner in DEFAULT_ADA_INSTRUCTIONS parity block if it generalizes (phantom failure claims, not just kanban)"
  status: done
  note: generalized — NO PHANTOM FAILURE line covers any tool/surface down-claim, committed 9c74c0c
- item: "optionally a scenario test: seed cms miss, ask board question, assert kanban is called"
  status: done
  note: tests/scenarios-live/kanban_phantom_unreachable.yaml (tier:full, calls_any:[kanban] gate); authored, not yet executed live
- item: "done-when: guidance shipped in tool_guide (+instructions if generalized) and a scenario or unit check shows the model attempts kanban before declaring it down"
  status: partial
  note: guidance committed on ada-voice dispatch branch (push guard-blocked on con01); unit check pins guidance, live scenario encodes the attempts-kanban assertion but awaits a staging run + deploy

lessons:
- ada-voice dispatch worktrees live INSIDE the chaba worktree as `ada-voice-wt/` and are tracked as a gitlink (mode 160000) — committing the submodule pointer is the chaba-side deliverable; `ada-voice-wt/` is also gitignored for stray files.
- `git push` is hard-blocked for ALL dispatch sessions on con01 (dispatch-guard), including ada-voice — leave commits on the dispatch branch and name the push requirement in the outcome; merge-sweep/operator lands it.
- ada-voice tests need runtime deps dep_stubs doesn't cover (httpx, PIL, numpy, websockets); a throwaway venv with pytest+pyyaml+httpx+pillow+numpy+websockets runs test_provider_events/test_card_ops_instructions fine without torch.
