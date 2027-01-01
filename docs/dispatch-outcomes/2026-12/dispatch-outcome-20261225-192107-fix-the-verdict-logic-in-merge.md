# dispatch-outcome — merge-sweep-zero-commit-false-negative (OPS-3359)

## What changed

`scripts/board/merge-sweep.py` — the verified gate no longer writes a
"no delivered work" zero-commit failure when the card's deliverable
already exists on master. When `produced_work()` proves the session
branch empty, `verify_gate()` now consults the new
`landed_evidence()` BEFORE the `no-op:` marker and the fail verdict:

- **(a) git cherry** — every commit outside base on the session head
  is patch-equivalent upstream (`-` lines only), bounded to
  `unmerged <= 30` so it stays cheap.
- **(b) card comms** — merge/ship-report lines (`merged`, `auto-merged`,
  `already in`, `landed`, `shipped`, `squash`) yield sha candidates
  (keyword-adjacent hex only) and `dispatch/<branch>` candidates (plus
  every `devin-task-<tid>` seen in comms). `_sha_on_base()` accepts a
  sha that is an ancestor of base OR patch-equivalent for a bounded
  non-ancestor side (the squash/PR close-out shape); a cached
  `git log --merges` subject index proves prior `dispatch/<tid>`
  branches named by "Merge branch '…'" / "Merge commit '<sha>'"
  subjects even after origin GC'd the branch.
- **(c) prior verified close + reopen** — `auto_close` stamped by a
  verified closer (merge-sweep / verify-closeout / kanban-act) plus a
  recorded reopen (comms fallback when `auto_close` is absent) returns
  a HOLD, not a verify: the weakest signal parks the card in review
  for a human — a reopen can mean new scope the empty run never
  attempted.

Verdicts: (a)/(b) evidence → `verified` → normal close path;
(c) → `verify_hold` + one comms note, card stays in review; no
evidence → the existing no-op-marker / zero-commit-fail path is
unchanged. `verify_gate()` gained `base_ref=""`; the only caller
(`_merge_head`) passes `origin/<base>`.

Trail: `docs/ssot/jobs/board/2026-12-25-merge-sweep-landed-work-rescue.yml`.

## Result

- `python3 -m pytest tests/board/test_merge_sweep.py -q` → **119
  passed** (113 baseline + 6 new), ~3m22s.
- New tests (`tests/board/test_merge_sweep.py`, "landed-work rescue"
  section): comms merge-sha on master verifies + auto-closes an empty
  re-dispatch; prior `dispatch/<tid>` branch named by a merge-commit
  subject verifies via the tid→branch join; comms sha that is not an
  ancestor but patch-equivalent (cherry-picked under a different sha)
  verifies; a comms "merged \<sha\>" whose sha resolves but is neither
  ancestor nor patch-equivalent still fails zero-commit (the lie
  doesn't excuse the empty run); auto_close+reopen holds in review
  (`verify_hold`, no `zero_commit` stamp); `landed_evidence` unit test
  for the cherry all-upstream proof.
- Test gotcha fixed during the run: a same-second `git cherry-pick`
  reproduces author+committer+timestamps → identical sha, silently
  collapsing the patch-equivalence fixture into ancestry; tests now
  `--amend` the picked commit (message doesn't feed patch-id).

## How to verify

```
python3 -m pytest tests/board/test_merge_sweep.py -q
# or just the new block:
python3 -m pytest tests/board/test_merge_sweep.py -q -k "landed or prior_verified"
```

Manual trace: card comms containing e.g.
`merge-sweep: merged <sha> (dispatch/<prior-tid> …) -> origin/master`
where `<sha>` is on `origin/master`, session branch empty → gate
verifies with why "card comms report <sha12> on origin/master — the
deliverable already landed" instead of `zero_commit` + requeue.

spec_coverage:
  - item: "before 'no delivered work', check whether the deliverable already exists on master — heuristic (1): branch/worktree diff empty BECAUSE commits are already in master's history (merge-base / cherry — commits present upstream)"
    status: done
    note: >-
      produced_work already returned False for ancestor/old-base heads;
      landed_evidence adds the cherry all-'-' proof for bounded
      non-ancestor heads and _sha_on_base's bounded cherry probe for
      comms-reported shas (squash/rebase close-outs).
  - item: "heuristic (2): card comms already reference a merge commit that exists on master"
    status: done
    note: >-
      comms sha candidates verified against base (ancestor or
      patch-equivalent); dispatch/<branch> candidates joined against
      merge-commit subjects on base via cached `git log --merges`.
  - item: "heuristic (3): the dispatch was a RE-dispatch of a card previously closed/verified"
    status: done
    note: >-
      _prior_verified_close: auto_close by a verified closer +
      recorded reopen -> hold in review (never fail); comms-only
      fallback for missing auto_close.
  - item: "in any of those cases the verdict should be 'work already landed' -> close or move to review, NOT failed"
    status: done
    note: >-
      (a)/(b) -> verified -> auto-close/review per close_hold_reason;
      (c) -> verify_hold stays in review; regression test asserts no
      zero_commit stamp and no 'verified gate failed' comms.
  - item: "regression test: simulate a card whose branch commits are already merged; merge-sweep must not write a zero-commit failure"
    status: done
    note: >-
      6 new cases in tests/board/test_merge_sweep.py incl. the
      empty-branch re-dispatch simulations for each evidence path and
      the negative unlanded-sha case; 119/119 pass.

lessons:
  - Same-second `git cherry-pick` in tests reproduces the identical
    commit sha (author+committer+timestamps all match) — amend the
    message to force a distinct sha when a fixture needs
    patch-equivalence, not ancestry.
  - `git cherry upstream head` marks `-` only when the head-side
    patch-id exists upstream; it silently prints nothing for an
    ancestor/equal head — guard with a non-empty `lines` check.
  - comms evidence needs keyword-adjacency (`merged <sha>`,
    `-> <sha>`): merge-sweep's own diagnostic lines quote shas in
    unrelated contexts and would false-positive a bare hex scan.
