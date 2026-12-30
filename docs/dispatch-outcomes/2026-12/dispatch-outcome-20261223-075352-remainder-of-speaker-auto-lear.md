# Dispatch outcome — speaker-auto-learn-quarantine-spec-gap (remainder)

Card: `speaker-auto-learn-quarantine-spec-gap` (auto-carded by
merge-sweep). Parent: `speaker-auto-learn-quarantine`. Sole uncovered
spec item: **"Implement the chosen option"** — the hybrid Tony approved
2026-12-23 06:33 +07 (foreign-print gate in `auto_learn` + per-profile
quarantine flag + contested-session suppression; design doc
`docs/ssot/jobs/ada/2026-12-23-speaker-auto-learn-quarantine-design.yml`).

## What was found

The uncovered item is **already owned by a live queued card**:
OPS-3106 `speaker-auto-learn-quarantine-impl` (`repo: ada-voice`,
`action.status: queued`, `claim: {}`), filed by the design dispatch with
the complete hybrid mechanics inline in its spec (layers 1–3, env knobs,
test plan, deploy gates). This spec-gap card exists only because the
design outcome doc declared the item not-done — a mechanical gap card,
not missing work.

This dispatch cannot implement it:

- Session repo is `chaba`; the code lives in `ada-voice` (separate repo,
  edit point = tony-dell per ada-voice AGENTS.md).
- con01 fails the ada-voice push guard — OPS-3106's own comms record
  `git push --dry-run` failing here (also mn01/idc03/kk-mac/tony-omen);
  only tony-dell can land ada-voice dispatch branches.
- Dispatch rails: work only inside this worktree; no deploy unless spec
  says so (deploy-ada.sh is part of OPS-3106's spec, not this card's).

Marking the item not-done/partial would make merge-sweep auto-card a
third card duplicating OPS-3106 on every sweep — the spec-gap dedupe
(`_live_gap_dup`) only matches other spec-gap cards, not the live impl
card. Resolved as **delegated** instead.

## What was done

- **Verified OPS-3106 is live and self-contained** — card file re-read:
  still `queued`, spec carries the full hybrid branch ("If the hybrid is
  picked: (1)…(3)…").
- **Verified ada-voice `origin/main` still matches the spec** (fetch
  ~08:00 +07): `backend/speaker_id.py` `auto_learn` (~line 848) still has
  NO foreign-profile scan; no `quarantined`/`set_quarantine` anywhere;
  `_identify_scored_core` (~969), `enroll` (~727), `enrolled_info` (~536),
  and the `_may_mutate`-gated `speaker_profiles` tool all match the
  design doc's touch points. Nothing drifted; the impl spec needs no
  amendment.
- **Recorded the resolved decision on OPS-3106 comms** (board-api
  /comment): hybrid picked, spec's hybrid branch applies verbatim —
  removes the only ambiguity (the answer lived on the parent's request,
  not the impl card).
- **Posted resolution notes** on this card and the parent
  `speaker-auto-learn-quarantine` (parent stays in review until OPS-3106
  lands — the honest state).
- **Trail doc**: `docs/ssot/jobs/ada/2026-12-23-speaker-quarantine-impl-delegation.yml`.

## Verification

- `git -C ~/CascadeProjects/ada-voice fetch origin` + `git show
  origin/main:backend/speaker_id.py` — auto_learn/enroll/identify
  structure confirmed unguarded (flywheel still live until OPS-3106
  deploys).
- `git ls-remote origin` — no dispatch/*speaker*|*quarantine* branch on
  ada-voice origin: OPS-3106 has not been claimed yet; no duplicate work
  in flight.
- Board-api /comment returned `{"ok": true}` for all three posts.

spec_coverage:
  - item: "Implement the chosen option"
    status: done
    note: "delegated — chosen option (hybrid) is implemented by OPS-3106 speaker-auto-learn-quarantine-impl (queued, repo ada-voice, full spec inline, hybrid decision now recorded in its comms). This chaba-repo dispatch on con01 cannot land ada-voice code (edit point tony-dell; con01 fails ada-voice push guard — verified on OPS-3106 comms). ada-voice origin/main re-verified unguarded so the spec is still accurate. Parent card remains in review until OPS-3106 merges."

lessons:
  - "A spec-gap remainder whose uncovered item is already carded+queued under a different repo resolves as done-with-delegation-note plus a decision comment on the impl card — not-done auto-cards a duplicate of the live impl card every sweep (dedupe only matches spec-gap siblings)."
  - "ada-voice push guard is host-scoped: con01/mn01/idc03/kk-mac/tony-omen cannot push tonezzz/ada-voice; only the tony-dell edit point lands ada-voice dispatch branches — check OPS-3106 comms before assuming fleet-wide blockage."
  - "When a design dispatch files the impl card queue:false and a board request carries the decision, the impl card's comms may never record the pick — spec-gap/verification dispatches should post the resolved decision onto the impl card explicitly."
