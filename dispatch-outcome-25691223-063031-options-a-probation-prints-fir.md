# Dispatch outcome — speaker-auto-learn-quarantine (design)

Card: `speaker-auto-learn-quarantine` — "speaker-ID auto-learn has no
quarantine — polluted profiles self-reinforce". Spec asked for a design
evaluating options (a) probation prints, (b) score+margin gate on
auto-learn, (c) per-profile contamination flag, with
`speaker_id.py _identify_scored_core` + `enroll()` own-voice guards as
the touch points.

## What was done

Design-only dispatch (card repo is `chaba`; the code lives in the
ada-voice repo whose edit point is outside this worktree). Verified the
mechanism against `/home/tony/CascadeProjects/ada-voice/backend/
speaker_id.py` @ tony-dell:

- `_identify_scored_core` already gates the *label* (threshold 0.45 +
  MIN_MARGIN 0.05 + hysteresis FIRST/SWITCH_AFTER=2) — but the margin is
  computed on score-mode scores at identify time.
- `auto_learn()` (the mutation path) checks ONLY the target's own
  prints (`own >= 0.60`) — it has **no foreign-profile check at all**,
  while `enroll()` already refuses audio matching another profile's
  prints (EnrollConflict). That asymmetry is the flywheel: a chunk that
  misidentifies as kk@0.66 merges into kk's prints unconditionally,
  dragging the centroid toward the foreign voice.
- Persistence (`_prints`/`_enrolled`/`_metadata` → JSON) already
  round-trips arbitrary meta keys — a quarantine flag slots in cleanly.

## Deliverables

- **Design doc**: `docs/ssot/jobs/ada/2026-12-23-speaker-auto-learn-quarantine-design.yml`
  — full analysis of (a)/(b)/(c), recommended 3-layer hybrid:
  1. **Foreign-print gate in `auto_learn`** (option b corrected — the
     literal "score>=threshold AND no competing profile within MARGIN"
     is ~80% redundant with the existing identify margin; the real fix
     is porting enroll()'s max-over-prints foreign scan into the learn
     path: refuse when `best_other >= own` or `best_other >=
     ADA_SPEAKER_AUTO_LEARN_FOREIGN_MIN` (default 0.60)).
  2. **Per-profile `quarantined` flag** (option c) — persisted meta key,
     auto_learn early-return, `speaker_profiles` quarantine/release
     actions, auto-set after N consecutive foreign-gate refusals +
     ops-event wire; cleared by release / force-enroll.
  3. **Contested-session suppression** (option a's usable slice) —
     SpeakerSession counts flip-churn + ambiguous verdicts; at
     `ADA_SPEAKER_SESSION_CONTESTED` (default 3) auto_learn is suspended
     for the session. Full per-print probation (schema v3) deferred as
     disproportionate.
- **Board request** raised on the card with the four options and the
  hybrid marked suggested — **answered by Tony 2026-12-23 06:33:
  "Hybrid (recommended)"**.
- **Follow-up card** `speaker-auto-learn-quarantine-impl` filed as
  OPS-3106 (repo: ada-voice, dispatch) and **queued** via /action
  do=queue after the hybrid answer landed — kanban-dispatch will claim
  it when fleet capacity frees. Its spec is self-contained (full
  layer-1/2/3 mechanics inline), so it does not depend on this branch
  merging first.

## Verification

- Code claims verified by direct read of `speaker_id.py` (lines
  848-879 auto_learn, 727-846 enroll, 969-1020 _identify_scored_core,
  1108-1231 SpeakerSession._identify) and `tools.d/speaker_profiles.py`
  on the tony-dell ada-voice checkout.
- Design doc YAML parses (same jobs-yml shape as sibling entries).

spec_coverage:
  - item: "Evaluate option (a) probation prints"
    status: done
    note: "analyzed in design doc — literal form self-defeating (first prints ARE enrollment); recommended session-granularity slice only, per-print schema v3 deferred"
  - item: "Evaluate option (b) auto-learn score>=threshold + no competing profile within MARGIN"
    status: done
    note: "analyzed — literal form redundant with existing identify margin; corrected form (foreign-print gate in auto_learn) recommended as layer 1"
  - item: "Evaluate option (c) per-profile contamination flag disabling auto-learn until manual re-enroll"
    status: done
    note: "analyzed — recommended as layer 2 with auto-set on refusal streaks + speaker_profiles quarantine/release actions"
  - item: "Needs design — _identify_scored_core + enroll() own-voice guards are the touch points"
    status: done
    note: "design doc answers the pointer: _identify_scored_core needs no change (margin already gates label); the gap is auto_learn lacking enroll()'s foreign-scan guard — port it"
  - item: "Implement the chosen option"
    status: not-done
    note: "hybrid approved by Tony 06:33 — implementation dispatched via OPS-3106 (queued); this card's scope was design"

lessons:
  - "auto_learn() and enroll() grew asymmetric guards by accident — any future print-append path must reuse the foreign-scan; worth a comment-level invariant in speaker_id.py when implemented"
  - "identify-time margin (MIN_MARGIN) protects the label only; mutation paths need their own evidence standard — 'the label committed' is not 'the print is safe to keep'"
  - "A repo:chaba card whose touch points live in ada-voice resolves to design doc + board request + queue:false impl card under dispatch rails (no foreign-checkout edits, no push)"
