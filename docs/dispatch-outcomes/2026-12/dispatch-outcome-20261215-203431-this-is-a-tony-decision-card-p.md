# Dispatch outcome — opencode-lane-promotion-decision (2026-12-15 20:34)

**no-op: the decision deliverable was already produced, posted, answered, and converted into follow-up work.**

## Verified upstream state

- Analysis trail is on the branch/HEAD:
  `docs/ssot/jobs/devnest/2026-12-15-opencode-lane-promotion-decision-analysis.yml`
  (commit `962cb00cd4f`). It records 1,762 dispatch starts over
  2026-11-15..2026-12-15: devin 1,257 (71%), opencode 364, claude 114,
  kk_mac 16, jules 11; read-only/report-shaped devin sessions estimated at
  ~15-25% (≈230-315/30d).
- The card already carries the decision-ready comment and request
  `opencode-lane-promotion-path-pick-the-di-f2265d` with options A/B/C.
- Tony answered that request at 2026-12-15 19:57: **C — hybrid** — promote
  only to S3 for free read-only/report work; code stays devin permanently.
- The prior re-dispatch already carded the execution work:
  `docs/ssot/kanban/cards/opencode-lane-s3-promotion-execute.yml`
  (OPS-2610, commit `19889f0cfc2`).

## Per-option summary already on the card

- **A — invest in full promotion:** multi-session, human-gated; ~5
  independent_devin verification sessions for the S2 pilot, and S5 code
  work still requires paid strong-tier models plus independent review, so
  it does not make the ~70% code volume free.
- **B — accept devin and optimize:** zero new lane work, but leaves the
  measured ~15-25% read-only/report spend on the paid lane permanently.
- **C — hybrid S3-only:** captures the free read-only/report fraction
  while keeping branch-code on devin; this is the option Tony selected.

## What changed in this session

Only this outcome doc. No card YAML edits, no board request re-raise, no
code/config changes, no push.

## How to verify

- Live card: `opencode-lane-promotion-decision` — request
  `opencode-lane-promotion-path-pick-the-di-f2265d` status `answered`,
  answer = C.
- Files: analysis yml above and
  `docs/ssot/kanban/cards/opencode-lane-s3-promotion-execute.yml`.
- Card comms include this run's `no-op:` marker.

lessons:
- Re-dispatched decision cards can arrive after the request is already answered; check live card requests/comms before re-running analysis or raising a duplicate request.
- A `no-op:` comms marker plus this outcome doc is the correct finish when the deliverable already merged and the decision already has a follow-up card.
