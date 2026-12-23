# Dispatch outcome — card-schema-program-registry-validation

Card: `card-schema-program-registry-validation` (ref KNB-1749)
Branch: `dispatch/25691219-104609-three-parts-1-program-registry` — 1 commit (`ecd14845354`), not pushed.

## What changed

**(1) Program registry** — new `docs/ssot/ssot.programs.yml`: canonical
`programs:` map seeded from all 16 live `program:` values on the board
(chaba-ci, logs-digest, edge-exhaust, edge-exhaust-program,
edge-exhaust-signal-geometry, nesttools, trading-lifecycle,
trading-strategy-evaluation(-program), vcast, set-trading-strategy,
devnest, trading-skill-gym, vi-value-investor, ai-workforce, OPS-2547)
plus `trl` and `chaba-phone` registered ahead of first use per the spec's
KNB-1749 note. Each entry carries `status`, optional `owner`, and either
`epic: <card-id>` (verified against the live board —
edge-exhaust-program, trading-strategy-evaluation-program,
trading-lifecycle-program all exist) or `epic_exempt: true` with a reason.
`config.lint` holds the severity ladder: `column: error`, everything else
`warn` during the ~2-week burn-in.

**(2) CI lint** — `scripts/ssot-validate-all.mjs` gained a cross-card
`kanban_schema_lint` pass inside its batched Python run: column must be in
the `ssot.kanban.yml columns[]` enum (live vocab verified: backlog, doing,
review, done, lab — no `queued` column exists; `queued` is an action
status), program must be registered, each used program needs an epic or
explicit exemption, `ref:` must be unique across cards/ + card-archive/
(`kind: card-history-archive` snapshots excluded), and spec/brief citing
live-infra identifiers (fleet hostnames, tailscale names, systemd units,
HA entity ids) warns when `spec_verified:` is missing or >90d
(`config.spec_freshness_days`). Lint output is recomputed every run via a
`Kanban schema:` prefix strip — safe under the result cache; registry +
kanban SSOT hashes folded into the cache key.

Baseline on the full tree (10,907 files): **0 errors, 530 new warnings**
— 489 spec-freshness, 41 ref-duplicate (incl. this card's own KNB-1749
dup with kanban-cms-attention-rollup-render-fixes). Zero program or
column violations: every live program value is registry-clean already.

**(3) Write-door validation** — new shared helper
`scripts/board/card_schema.py` (registry + column enum + INFRA_RE +
freshness, mtime-cached). board-api `do_create` appends `schema:` comms
warnings and folds them into the response message; `do_card_set` re-checks
the resulting card the same way (it can't set program itself, but no write
path stays silent). `merge-card-yaml.py` prints `schema warning —` lines
to stderr on merged cards (verified live: bogus program warns, rc stays 0).
All non-blocking during burn-in.

**Docs** — `program:` and `spec_verified:` documented in
`ssot.kanban.yml card_schema` + `templates/card.yml`; registry pointer
added to the `programs:` section; file registered in
`ssot.registry.ssot-core.yml`.

## Verification

- `node scripts/ssot-validate-all.mjs` full run: 10,907 files, 0 errors,
  637 total warnings (530 kanban-schema baseline + pre-existing).
- `python3 -m unittest tests.board.test_card_schema` — 10 tests OK
  (new file covering registry seed, warnings, freshness stamp logic).
- `tests.board.test_board_api_mutations`, `test_card_io_atomic`,
  `test_ssot_validate_all.mjs`, `board-api.py --selftest`,
  `merge-card-yaml.py --selftest` — all pass.
- Pre-commit gate ran clean on commit (SSOT validation + optimize gate).

## Notes / follow-ups

- Flip `config.lint.program|epic|ref_unique|spec_freshness` to `error` in
  `ssot.programs.yml` after ~2 weeks once the warning baseline is worked
  down — that's the burn-in ladder the card spec asked for.
- 489 cards cite infra identifiers without `spec_verified` — expected;
  the warning is the nudge to stamp the field on next touch.
- `OPS-2547` is registered but flagged in its note as a misfiled
  ref-shaped slug — rename candidate, not a new program.

lessons:
- ssot-validate-all caches per-file results including lint output — cross-file lint must strip+re-emit its own prefixed messages every run or cache hits double-report and go stale.
- card-archive/*.yml holds kind:card-history-archive comms snapshots, not cards — card-field lint must skip them by kind, not by directory.
- board-api do_card_set admits only routing fields (lane/executor/model/tags) — program warnings there are post-edit re-checks, not admission validation.
