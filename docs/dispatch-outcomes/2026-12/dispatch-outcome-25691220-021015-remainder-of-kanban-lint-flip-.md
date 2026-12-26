# Dispatch outcome — kanban-lint-flip-deadline-spec-gap (remainder)

## What this dispatch did

Verify-only remainder: the implementation was already merged to
origin/master by dispatch 20261220-011330 (merge 1c164b0d, card comms
2026-12-20 01:35). It was held in review solely because that run's
outcome doc marked the DONE WHEN items `partial` — con01 has no node,
so promotion was proven via extracted Python rather than the real
script. This run re-verified every DONE WHEN item end-to-end on
tony-dell with node v26.13.1. **No source changes were needed.**

## Verification evidence (real `node scripts/ssot-validate-all.mjs`)

- **flip_after exists** — `docs/ssot/ssot.programs.yml` `config.lint.
  flip_after: "2026-12-26"`, confirmed on `origin/master` via
  `git show origin/master:docs/ssot/ssot.programs.yml`.
- **sev logic honors it** — `scripts/ssot-validate-all.mjs` on master
  carries `LINT_FLIP_RULES = {program, ref_unique}` +
  `_kanban_lint_gate()`; program (~L450) and ref_unique (~L479) call
  sites route through the gate, column/spec_freshness/epic keep
  `_kanban_lint_sev`.
- **promotion behavior in lint output** — three live runs:
  - Baseline (flip_after=2026-12-26, real date): 9,850 files, **0
    errors**, 532 warnings (414 = spec_freshness burn-in baseline),
    exit 0 — gated-rule baseline is clean, flip lands green.
  - flip_after=**2026-12-19** + two scratch cards (bogus `program:`,
    colliding `ref:`): exit **1**, 3 errors each suffixed
    `[burn-in flip_after 2026-12-19 passed — warn promoted to error]`.
  - flip_after restored to 2026-12-26, scratch cards still present:
    exit **0**, same violations as plain warnings with **no** promotion
    note — proves the gate is date-driven.
  - Scratch cards deleted; final run 9,850 files, 0 errors, exit 0;
    `git status` clean.
- **PR merged** — the change is on `origin/master` (verified file
  contents above + card comms merge record 1c164b0d). Dispatch flow
  merges via merge-sweep; no PR artifact exists by design.
- WORK item 4 (docs) also confirmed on master:
  `docs/ssot/kanban/ssot.kanban.yml` `card_schema.program` /
  `spec_verified` notes document the hard deadline and the
  spec_freshness exclusion.

## Deliverables

- `docs/ssot/jobs/kanban/2026-12-20-kanban-lint-flip-deadline-verify.yml`
  — verification trail (runs, commands, sample output).
- This outcome doc. No code/config changes; tree left clean.

spec_coverage:
  - item: "Add config.lint.flip_after: YYYY-MM-DD to ssot.programs.yml (~2026-12-26)"
    status: done
    note: "flip_after: \"2026-12-26\" on origin/master (verified via git show)"
  - item: "sev logic honors flip_after — warn->error for gated rules (program, ref_unique) past the date, greppable promotion message"
    status: done
    note: "_kanban_lint_gate + LINT_FLIP_RULES on master; promotion proven live both directions this run"
  - item: "Burn-down check before flip — lint clean or extend flip_after with comment"
    status: done
    note: "re-verified: 0 program/ref_unique/epic/column violations across 9,850 files; only spec_freshness warns (deliberately outside flip set)"
  - item: "DOCUMENT in ssot.kanban.yml card_schema program/spec_verified notes that burn-in lints have a hard deadline"
    status: done
    note: "both notes present on origin/master, incl. spec_freshness exclusion rationale"
  - item: "DONE WHEN: flip_after exists, sev logic honors it, promotion behavior shown in lint output, PR merged"
    status: done
    note: "all four verified live with real node run this dispatch; merged via 1c164b0d — prior 'partial' was a no-node-on-con01 tooling artifact"

lessons:
  - spec-gap "partial" marks caused by missing tooling (no node on the runner) are verify-remainders, not code gaps — re-run the real binary on a host that has it before assuming work remains.
  - `node scripts/ssot-validate-all.mjs` full run is ~90s cold / <1s cache-warm; editing ssot.programs.yml or the .mjs self-invalidates .cache/ssot-validate.json via configHash — expect a full revalidate after any lint-config touch.
  - To exercise gated lint rules you need an actual violation: baseline is clean, so drop scratch card files under docs/ssot/kanban/cards/ (bogus program:, duplicated ref:) — the lint scans every card file regardless of CLI file args.
  - Two scratch cards sharing one ref trigger ref_unique on BOTH (live×live collision); keep scratch refs obviously fake (SCRATCH-*) so a missed cleanup is greppable.
