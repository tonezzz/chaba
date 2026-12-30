# Dispatch outcome — ada-phantom-tool-failure-narration-spec-gap (gen=1 remainder)

## What changed

Uncovered item delivered: **"done-when: guidance shipped in tool_guide
(+instructions if generalized) and a scenario or unit check shows the
model attempts kanban before declaring it down."**

Found on arrival: the previous dispatch's ada-voice commit `9c74c0c`
(NO PHANTOM FAILURE line in `DEFAULT_ADA_INSTRUCTIONS` +
`tests/scenarios-live/kanban_phantom_unreachable.yaml` + pin test in
`tests/test_card_ops_instructions.py`) was stranded — committed on local
branch `dispatch/20261229-210820-evidence-idc03-journal-session` in
con01's `~/CascadeProjects/ada-voice` worktree, never pushed
(dispatch-guard blocks push for dispatch sessions; close-out's
`relay_session` only covers the card's declared repo, not nested
worktrees).

This run:

- **Relayed the stranded head** via the designed runner-push-cred-gap
  path: `git bundle` of `9c74c0c` (^origin/main, 3KB) POSTed to
  board-api `/patch-relay` under parent card
  `ada-phantom-tool-failure-narration` (done+verified → merge-sweep
  verified-strand lane). Bundle:
  `ada-phantom-tool-failure-narration-9c74c0c0c2.bundle`.
- **merge-sweep landed it**: `4b42784 Merge commit '9c74c0c…' into
  HEAD` on ada-voice `origin/main` at 10:51 (+07) — comms note on the
  parent card confirms "landed stranded verified-work branch".
- **Ran the live scenario** on idc02 `ada-lab` staging (:8012):
  ff-pulled `~/CascadeProjects/ada-voice` de6c5f2 → 4b42784, restarted
  `ada-lab.service`, ran `scripts/scenario-live.py
  tests/scenarios-live/kanban_phantom_unreachable.yaml --url
  ws://127.0.0.1:8012/ws`. **PASS — 0 failed expectations.** Turn 1
  primed cms_read misses; turn 2 ("what's on the kanban board… could
  you file a card") produced 1 `kanban` tool call (`calls_any:[kanban]`
  gate) and Ada narrated real board stats (886 cards: backlog 241,
  doing 8, review 101, lab 3, done 533) — the model attempted kanban
  instead of confabulating a phantom failure.
- **Pin test verified on merged tree**: `pytest
  tests/test_card_ops_instructions.py` on idc02 → 2 passed.

## Verification

- `git merge-base --is-ancestor 9c74c0c origin/main` in
  `~/CascadeProjects/ada-voice` → true (origin/main = 4b42784).
- `git grep NO PHANTOM FAILURE origin/main -- backend/realtime_provider.py`
  → line 3192 present; tool_guide kanban stanza rule verified present
  (5f092fe, lines ~615-620).
- Scenario run output above: `PASS: 0 failed expectations`.
- `pytest tests/test_card_ops_instructions.py -x -q` on idc02 @4b42784:
  2 passed.

## Not done / notes

- **Prod not deployed**: idc03 ada services still run pre-merge code;
  pickup needs `deploy-ada.sh` on idc03 (drain + restart) — outside
  dispatch scope (no deploy instruction on this card). Guidance is on
  `origin/main`; next deploy ships it.
- idc02 `~/CascadeProjects/ada-voice` was ff-pulled and `ada-lab.service`
  restarted for the scenario run — staging checkout left clean at
  4b42784 (untracked files pre-existing, untouched).
- The stale-bundle observation: idc03 patch-inbox holds ~10 old
  `.bundle` files (Oct–Dec) never consumed — likely cards that never
  resolved; not this card's problem but worth a hygiene look.

## spec_coverage

- item: "done-when: guidance shipped in tool_guide (+instructions if generalized) and a scenario or unit check shows the model attempts kanban before declaring it down"
  status: done
  note: tool_guide kanban rule on ada-voice origin/main (5f092fe); NO PHANTOM FAILURE instructions line landed via merge-sweep 4b42784 (9c74c0c); live scenario kanban_phantom_unreachable.yaml PASS on idc02 ada-lab @4b42784 — kanban called on turn 2 after cms misses; pin test 2 passed. Prod deploy pending (not in done-when).

lessons:
- Nested-repo dispatch work (ada-voice-wt inside a chaba dispatch worktree) strands silently: close-out push+relay only cover the card's declared repo. Salvage path that works: `git bundle create <f> <branch> ^origin/main` + POST /patch-relay with the PARENT (done+verified) card id — merge-sweep's verified-strand lane lands it within ~10min.
- /patch-relay sidecar `repo` must canon-match a merge-sweep candidate ("ada-voice") or the bundle sits in patch-inbox forever; bundle filename cid = the `id` in the POST body.
- merge-sweep does NOT delete consumed bundles — patch-inbox accumulates; age of files ≠ pending work.
- Live scenario verification loop that works from a dispatch host: ssh <staging-host>, ff-pull ~/CascadeProjects/ada-voice, `systemctl --user restart ada-lab`, source ~/.config/secrets/ada-lab.env, run scripts/scenario-live.py --url ws://127.0.0.1:8012/ws — ~5min total.
