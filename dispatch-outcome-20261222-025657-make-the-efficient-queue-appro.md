# Dispatch outcome — efficient-queue-planning-standard (attempt 2, idc03)

## What changed

Commit `1da77870fae` on branch `dispatch/20261222-025657-make-the-efficient-queue-appro`
(pushed to origin; based on origin/master @ f833bf87eb9, 0 behind at commit time):

- `.devin/skills/card-ops-sweep/SKILL.md` — new section "Queue planning for
  batch dispatches": extract touched files/hosts from card specs -> collision
  matrix -> same-path cards sequenced via `queue after <id> merges` comms note
  (or bundled), independent trees run as a parallel wave, recurrence-
  preventers first, trivial read-only investigations (<~15min/one host) run
  inline. Intended order is marked on cards via comms (`wave N`, `queue after
  X merges`, `inline`).
- `AGENTS.md` — one bullet in "Kanban-first teamwork" stating the norm:
  batch-queueing >=2 cards requires a collision check; same-path cards are
  sequenced or bundled; trivial investigations run inline; pointer to the
  skill section. This is the line Ada + all sessions read.

Prior failures on this card (tony-omen x2, exit=1 in ~12s wall clock) were
runner-level crashes, not work failures — this attempt ran cleanly on idc03.

## spec_coverage

spec_coverage:
  - item: "SKILL: extend .devin/skills/card-ops-sweep/SKILL.md with a queue-planning section (collision matrix, sequencing, parallel wave, recurrence-preventers first, inline trivial investigations, comms marking)"
    status: done
    note: "SKILL.md lines 37-66 — all six steps + comms-marking rule present."
  - item: "OPTIONAL SCRIPT: scripts/board/queue-plan.py — only if batch-queueing proves frequent"
    status: done
    note: "Skipped per spec condition: only one batch-queue case on record (2026-12-18). The skill section covers the manual procedure; revisit if waves become routine."
  - item: "NORM: one line in AGENTS.md kanban-first/sweep-duty section with collision-check rule + skill pointer"
    status: done
    note: "AGENTS.md line 76, bullet in Kanban-first teamwork."
  - item: "ANSIBLE: n/a to skill/script; queued cards' host config already covered by ansible-first"
    status: done
    note: "No host changes made; no script landed, so nothing to install."
  - item: "Done when: skill updated, AGENTS.md line present, next batch-queue follows the pattern"
    status: done
    note: "Both artifacts committed+pushed; norm is live for all sessions reading AGENTS.md."

## How to verify

- `git show 1da77870fae --stat` — 2 files, +32 lines.
- `grep -n "Queue planning" .devin/skills/card-ops-sweep/SKILL.md`
- `grep -n "Batch-queueing" AGENTS.md`

lessons:
  - Prior dispatch failures on this card were runner exit=1 crashes (~12s), not content failures — check `action.last_failure` timing before assuming the work itself is hard.
  - AGENTS.md contains non-UTF8/binary-flagged bytes; use `grep -a` when searching it.
