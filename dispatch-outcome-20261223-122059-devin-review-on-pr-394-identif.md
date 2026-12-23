# Dispatch outcome — merge-sweep-spec-gap-chain-budget

Card: merge-sweep-spec-gap-chain-budget (OPS-2952)
Branch: dispatch/20261223-122059-devin-review-on-pr-394-identif
Commit: 210eb0ce97f — "merge-sweep: bound spec-gap follow-up chains (chain-wide attempt budget)"

## What changed

`scripts/board/merge-sweep.py` — `_maybe_card_spec_gap` now enforces a
chain-wide attempt/progress budget before auto-carding a spec-gap
follow-up:

- **Ancestry (req 1):** read from each card's own spec header —
  line-anchored `REMAINDER of <cid>` / `Parent card: .../<cid>.yml`
  pointers carry the full untruncated parent id, so legacy `-spec-gap`
  ids, the pre-#394 `-spe` truncation, and `-spec-gap-<sha6>` hash ids
  (whose 44-char prefixes make position unrecoverable from the id) all
  resolve identically. A `spec-gap-chain: gen=.. root=.. sig=.. run=..`
  marker line is written into every NEW child's spec so the budget
  survives ancestors aging out of `cards/` (cap archive). An id-suffix
  depth counter remains as a floor for legacy cards with no spec
  ancestry.
- **Budget (req 2):** `{depth, run, root}` = element-wise max of three
  lower-bound estimators (marker, live `by_id` spec-walk, id floor).
  `run` = trailing run of identical uncovered-set sigs in the chain's
  report sequence; `depth` = visible spec-gap generations.
- **Progress distinction (req 3):** `_spec_gap_sig` (sorted,
  whitespace-normalized) compares each report to the chain history —
  identical uncovered items extend `run`; any changed item set resets
  it to 1 (new evidence continues within the depth cap).
- **Exhaustion (req 4):** `run > MERGE_SWEEP_SPEC_GAP_SAME_RUN` (3) or
  `depth >= MERGE_SWEEP_SPEC_GAP_MAX_DEPTH` (8) stamps
  `action.sweep.spec_gap_budget_<sig8>` once, posts a comms line, and
  raises a `spec-gap-budget` board request (options retry/hold/close,
  suggested retry). The card stays in review behind the spec-coverage
  hold + open request; repeat hits are silent while a request is open
  and re-raise only after a human answers — the automation never
  self-spends. `_live_gap_dup` precedence is unchanged.
- **Tests (req 5):** `SpecGapChainBudgetTest` — 9 tests covering short
  legacy chains (+ idempotent second pass), hash-suffixed chains,
  progress-transition run reset, changed gap text, marker carry with
  `by_id=None`, depth cap on sig-alternating chains, live-dup
  precedence, and header-spoof guards.

## Verification

- `pytest tests/board/test_merge_sweep.py` — **111 passed** (17
  spec-gap tests incl. 9 new).
- Real-board replay of `_spec_gap_chain_state` over the live card
  corpus (1156 cards): the observed `mddb-embed-throughput-idc03`
  4-generation chain reports `run=4/depth=4` at its tip and the
  `ops-report-distill-flaky-mdbl-timeouts` chain (incl. the `-spe`
  truncated id) reports `run=4/depth=3` — both would now hold + raise
  `spec-gap-budget` instead of carding generation 5.
- Design trail: `docs/ssot/jobs/ops/2026-12-23-merge-sweep-spec-gap-chain-budget.yml`.

spec_coverage:
  - item: "1. Detect ancestry across legacy -spec-gap ids and hash-suffixed -gap-<sha> ids without relying on ambiguous truncation"
    status: done
    note: "REMAINDER-of/Parent-card spec pointers + spec-gap-chain marker; verified on real '-spe' truncated and '-spec-gap-<sha>' cards (merge-sweep.py _spec_gap_parent_id/_spec_gap_walk_state)"
  - item: "2. Carry or derive a chain generation/attempt count so a repeated unchanged gap stops spawning fresh dispatches after a bounded budget"
    status: done
    note: "spec-gap-chain marker carried on new children + walk-derived depth/run; SPEC_GAP_SAME_RUN=3 / SPEC_GAP_MAX_DEPTH=8 env-tunable"
  - item: "3. Distinguish no progress / same uncovered items from genuinely new uncovered work; new evidence may continue within policy"
    status: done
    note: "_spec_gap_sig run resets to 1 on any changed item set; test_changed_gap_text_is_new_evidence + progress-transition test"
  - item: "4. When budget is exhausted, leave the card in review or backlog with a clear human request/options instead of silently suppressing the gap"
    status: done
    note: "spec_gap_budget_<sig> stamp + spec-gap-budget request (retry/hold/close, suggested retry); card stays in review behind hold+request"
  - item: "5. Add regression tests covering short legacy chains, long hash-suffixed chains, duplicate same-gap reporting, and genuinely changed gap text"
    status: done
    note: "SpecGapChainBudgetTest: 9 tests — legacy chain exhaustion+idempotence, hash chain, same-gap run bounding, changed-text continuation, marker fallback, depth cap, live-dup precedence"

## Notes / follow-ups

- Legacy chains without markers rely on the `by_id` walk while
  ancestors exist in `cards/`; once one new-generation child is
  created the marker carries gen/run forward permanently. Chains whose
  ancestors are ALL already archived degrade to the id-floor estimate
  (still bounded by depth cap once a marker exists).
- `run`/`depth` estimators are lower bounds combined by max — a
  hand-edited spec could under-count, never over-count progress.
- Deploy note: merge-sweep runs from the served checkout on idc03 —
  the fix takes effect on the next repo-sync after merge, no unit
  changes needed.

lessons:
  - spec-gap child ids are NOT ancestry: '-spec-gap-<sha6>' hash children share the parent's 44-char prefix every generation — only the spec's REMAINDER-of/Parent-card lines carry the true parent id.
  - _live_gap_dup only sees LIVE cards — sequential spec-gap generations recurse precisely when the previous gen went terminal; chain budget must count terminal ancestors too (the walk does).
  - Cards DO leave cards/ (cap archive) — carry chain counters in the child's own spec marker or long chains silently lose their budget history.
  - Reported gap items are verbatim-stable across generations (agents copy spec_coverage item text) — _spec_gap_sig matching is reliable for same-gap detection.
