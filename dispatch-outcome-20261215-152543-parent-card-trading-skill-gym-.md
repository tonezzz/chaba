# Dispatch outcome — skill-gym-slice4-skill-registry-eval-door (attempt 2)

Card: `skill-gym-slice4-skill-registry-eval-door` (DEV-2554, parent
DEV-2430 trading-skill-gym). Prior attempt died in ~7s on the
executor=claude lane before producing anything; this run is devin on
tony-macbook and completed the full slice.

## What changed

- `scripts/vi-evaluate.py` — added `import yaml`, `SKILLS_DIR`,
  `_validate_skill()`, `load_skill_registry()` (skills/*.yml merge into
  the strategy set under `skill-<id>` ids — builtins untouchable,
  malformed files skipped with a warning in monthly runs, strict mode
  for the door); extracted `prepare_data()` from `main()` so the door
  scores skills on byte-identical data; `evaluate()` gained a
  `horizons` param; `main()` resolves builtins+skills (`--strategy`
  accepts `skill-<id>`, `--no-skills` opts out).
- `scripts/vi-skill-eval.py` — NEW eval door. `--skill <file.yml>` →
  strict schema validation → screen stage (last 10 score dates, pass =
  sufficient data + positive 3m IC mean) → on pass, full walk-forward
  + stats layer across builtins + registered skills + the file →
  prints `skill-eval-verdict` JSON (stage reached, metrics-contract
  result, acceptance block). Read-only on ledgers/reports.
- `skills/dividend-owner.yml`, `skills/vi-v1-no-quality.yml` — dogfood
  encodings of the two vi-eval-2026-12-14 leaders.
- `docs/kb/skill-gym.md` — schema, ladder stages, acceptance gate,
  clawbot/hermes submit/eval/retrieve workflow.

## Acceptance gate status

`accepted` requires DSR>=0.95 AND sealed-OOS pass. Sealed-OOS is slice
5, not built — the door emits `sealed_oos.status: "stub"`,
`sealed_oos_pass: null`, `accepted: false` always; DSR-passers get
`verdict: "oos-pending"`.

## Dogfood verification (real run, full universe)

Both skills ran the door end-to-end on tony-macbook (Yahoo+siamchart,
79/80 names fetched, THCOM.BK no-bars as in the 12-14 report):

- `skill-dividend-owner`: screen pass → walkforward; IC12=0.2078,
  net excess +16.31%, DSR=0.883 → verdict `rejected` (DSR<0.95).
- `skill-vi-v1-no-quality`: screen pass → walkforward; IC12=0.2568,
  net excess +13.34%, DSR=0.872 → verdict `rejected`.
- **Identity check:** recomputed builtin vs skill spec on the same
  cached panel — signals AND full eval dicts bit-identical for both
  pairs (only id/desc differ by design).
- vs the 12-14 report the strategy-local metrics match to ~1e-7; one
  extra panel row (1422 vs 1421) because a bar day landed since —
  expected drift, not a skill defect. DSR shifted (0.903→0.883) because
  n_trials is now 15 (skills joined the ensemble) — correct behavior.

## How to verify

```
python3 scripts/vi-skill-eval.py --skill skills/dividend-owner.yml
python3 scripts/vi-evaluate.py --strategy skill-dividend-owner
python3 -c "import importlib.util; ..."   # loader smoke (see card comms)
```

Verdict artifacts from this run: /tmp/verdict-dividend-owner.json,
/tmp/verdict-vi-v1-no-quality.json (ephemeral; rerun to reproduce).

## Notes / follow-ups

- Monthly `vi-eval` now scores 15 strategies (13 builtins + 2 skills)
  automatically; a bad skill file warns and is skipped.
- Screen stage is intentionally permissive (filter, not verdict) —
  documented in docs/kb/skill-gym.md.
- Slice 5 (sealed-OOS) remains the blocker for any `accepted` verdict.

lessons:
- Cross-sectional rank strategies can't be smoke-tested with --limit N
  (ranks change); dogfood identity checks must run the full universe.
- The panel cache keys on the symbol set — a --limit run poisons
  panel-th.json for the full universe (self-heals on next full run,
  but rebuilds once).
- vi-evaluate.py has no subcommands; sibling scripts import it via
  importlib.util.spec_from_file_location because of the dash in the
  filename — reuse that _load() pattern for the door.
