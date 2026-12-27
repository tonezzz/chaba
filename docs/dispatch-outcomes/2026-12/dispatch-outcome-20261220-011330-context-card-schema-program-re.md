# Dispatch outcome — kanban-lint-flip-deadline (attempt 2)

## What changed

- `docs/ssot/ssot.programs.yml` — added `config.lint.flip_after: "2026-12-26"`
  (one week out per spec suggestion) with a comment block explaining the
  promotion contract: extend the date with a comment rather than let CI
  go red; `epic`/`spec_freshness` are outside the flip set.
- `scripts/ssot-validate-all.mjs` — new `_kanban_lint_gate(lint_cfg, rule,
  today)` helper + `LINT_FLIP_RULES = {program, ref_unique}`. Once
  `today > flip_after`, a configured `warn` on a gated rule is emitted as
  an error with a greppable suffix:
  `[burn-in flip_after YYYY-MM-DD passed — warn promoted to error]`.
  `program` and `ref_unique` call sites now use the gate; `column`,
  `epic`, `spec_freshness` keep the existing severity path.
- `docs/ssot/kanban/ssot.kanban.yml` — `card_schema.program` and
  `card_schema.spec_verified` notes now document the hard deadline and
  that spec_freshness is deliberately outside the promotion set.

## Burn-down check (spec item 3)

Replicated the embedded kanban lint in Python (no node on con01) over all
1,072 card files: **0 violations** for every gated rule — program 0,
ref_unique 0, epic 0, column 0. Only `spec_freshness` warns remain
(409, legacy baseline; stays warn). The 2026-12-26 flip lands on a clean
board — no extension needed.

## Verification

- Extracted the generated Python batch script from the `.mjs` (JS
  template-literal unescape + `${SSOT_DIR}`/`${pathsStr}` substitution)
  and ran it against the real `docs/ssot` tree.
- With `flip_after: "2026-12-19"` (yesterday) + a scratch card carrying
  `program: bogus-unregistered-program`: result was `valid=False`, error
  `Kanban schema: program 'bogus-unregistered-program' is not in
  ssot.programs.yml — register it or fix the slug [burn-in flip_after
  2026-12-19 passed — warn promoted to error]`.
- With `flip_after: "2026-12-26"` restored: same card → `valid=True`,
  plain warning without the promotion note. Scratch card deleted.
- Both edited YAML files parse clean; `git status` shows only the three
  intended files modified.

## Prior failure

Attempt 1 never ran the task — zombie claim / fleet devin concurrency
cap. No code was attempted; this run is the first implementation.

spec_coverage:
  - item: "Add config.lint.flip_after: YYYY-MM-DD to ssot.programs.yml (~2026-12-26)"
    status: done
    note: "flip_after: \"2026-12-26\" added under config.lint with burn-in contract comment"
  - item: "sev logic honors flip_after — warn->error for gated rules (program, ref_unique) past the date, greppable promotion message"
    status: done
    note: "_kanban_lint_gate in ssot-validate-all.mjs; verified error+note with flip_after=yesterday, warn with flip_after=future"
  - item: "Burn-down check before flip — lint clean or extend flip_after with comment"
    status: done
    note: "0 gated-rule violations at baseline (program/ref_unique/epic/column all 0); spec_freshness's 409 warnings stay warn by design"
  - item: "DOCUMENT in ssot.kanban.yml card_schema program/spec_verified notes that burn-in lints have a hard deadline"
    status: done
    note: "both field notes updated; spec_verified note records it is outside the flip set"
  - item: "DONE WHEN: flip_after exists, sev logic honors it, promotion behavior shown in lint output, PR merged"
    status: partial
    note: "first three verified in-worktree; merge happens via dispatch close-out (no push per dispatch rules)"

lessons:
  - con01 has no node — scripts/ssot-validate-all.mjs can't run here; extract the embedded Python (unescape `\\`->`\`, `${SSOT_DIR}`/`${pathsStr}` substitution) and run it with python3 directly for lint testing.
  - The mjs validator caches per-file results in .cache/ssot-validate.json keyed on file+config hash — editing ssot.programs.yml or the .mjs self-invalidates, but testing via the extracted python bypasses the cache entirely.
  - JS template-literal line continuations (`\` + newline) inside the embedded python must be stripped during extraction or ast.parse fails on continuation lines.
