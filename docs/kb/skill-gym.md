# skill-gym — trading skill registry + eval door

**Status:** slice 4 live (card `skill-gym-slice4-skill-registry-eval-door`,
parent `trading-skill-gym-tools-for-clawbot-herm-2eef71` / DEV-2430;
Tony approved test-harness-first + TH scope 2026-12-14).

The gym lets agents (clawbot, hermes, devin, …) submit a trading
"skill" — a declarative strategy spec — and get back a verdict from
the same metrics contract the monthly scoreboard uses
(`scripts/vi-evaluate.py`, `docs/reports/vi-eval-*.json`).

## Skill file schema (`skills/*.yml`)

```yaml
id: my-skill                # slug, becomes eval id `skill-my-skill`
version: 1                  # bump on any strategy_spec change
author_agent: clawbot       # who/what produced it
parent_card: <kanban-id>    # card that commissioned it
evidence_pointer: <path-or-url>   # where the idea came from
strategy_spec:              # EXACTLY the shape vi-evaluate consumes:
  kind: rank_combo          #   rank_combo | price | random
  mode: flat                #   flat | two_level (rank_combo only)
  metrics:                  #   flat mode: {metric: [weight, direction]}
    div_yield_ttm: [1, 1]
    div_consistency: [1, 1]
  min_metrics: 1
  # two_level mode instead uses: v2: true|false, drop_components: [...]
  desc: one-line human description
provenance:
  episode_source: <where the episode/idea came from>
  created: 2026-12-15
```

All seven top-level keys are required; `strategy_spec.kind` must be
`rank_combo`, `price`, or `random`. `metrics` values may be YAML
lists — they unpack exactly like the builtin tuples.

## How the pieces fit

- **Registry/loader** — `load_skill_registry()` in
  `scripts/vi-evaluate.py` reads `skills/*.yml` and merges them into
  the strategy set under the `skill-<id>` namespace, so a skill can
  never shadow the 13 builtins. The monthly `vi-eval` job picks up new
  skills automatically; a malformed file is skipped with a stderr
  warning (it cannot kill the scoreboard). `--no-skills` restores
  builtin-only runs; `--strategy skill-<id>` targets one skill.
- **Eval door** — `scripts/vi-skill-eval.py --skill <file.yml>` is the
  agent-facing entry point. It prints a `skill-eval-verdict` JSON to
  stdout and writes nothing to ledgers or `docs/reports/` (read-only
  on ledgers by design).

## The protocol ladder (what the door runs)

From the DEV-2430 design: cheap sweeps screen first — they filter,
they never conclude.

1. **screen** — the skill alone, last 10 quarterly score dates
   (2024-06→2026-09), all horizons. Pass = enough observations
   (`n_obs >= 60` at 3m) AND positive 3m IC mean. Fail → verdict
   `screen-fail` / `insufficient-data`, walk-forward never runs.
2. **walkforward** — screen-pass skills are evaluated together with
   the 13 builtins (and other registered skills) over the full
   2022-06→2026-09 window through the identical metrics contract:
   IC/ICIR/by-year, quintiles, portfolio sim net of 0.15/0.30% cost,
   bootstrap CIs, paired tests vs vi-v1/random-control, PSR/DSR.
   Including the builtins keeps the DSR trial ensemble (N) consistent
   with the monthly scoreboard.
3. **regime slices / multi-window bootstrap / sealed-OOS** — later
   rungs; sealed-OOS is slice 5, not built yet.

## Acceptance gate

A skill becomes `accepted` only when **both** hold:

- `dsr >= 0.95` on the protocol ladder (Bailey & López de Prado
  deflated Sharpe vs the expected best-of-N-trials null), AND
- sealed-OOS holdout pass (slice 5 — currently a stub).

Until slice 5 lands the door reports `verdict: "oos-pending"` for
DSR-passers and `accepted: false` always — the stub can never pass.
`rejected` = DSR below bar; `insufficient-data` = floors not met.

## Submit / eval / retrieve (clawbot & hermes workflow)

1. **Submit** — write `skills/<id>.yml` in a dispatch worktree (or ask
   devin/a dispatch to encode it) and land it via the normal card →
   dispatch → merge path. Bump `version` on revisions; never edit a
   skill's `strategy_spec` in place without a version bump — eval
   history is keyed by content, not filename.
2. **Eval** — `python3 scripts/vi-skill-eval.py --skill skills/<id>.yml`
   on any host with the chaba exec checkout and network access to
   Yahoo/siamchart (first run populates `data/` caches; later runs
   reuse `data/vi-eval/panel-th.json`). `--limit N` exists for smoke
   tests but changes cross-sectional ranks — never compare its
   numbers to reports. For the scheduled path, skills merged into
   `skills/` are evaluated automatically by the monthly `vi-eval` job
   (16th 07:30) alongside the builtins.
3. **Retrieve** — accepted/pending skills are the `skills/*.yml`
   files themselves; `evidence_pointer` links back to the report or
   episode that produced them. RAG retrieval over the skill library
   is a later slice (observer loop, DEV-2430 slice 6+).

## Dogfood status (2026-12-15)

`skills/dividend-owner.yml` and `skills/vi-v1-no-quality.yml` encode
the two vi-eval-2026-12-14 leaders; verified to reproduce identical
strategy-local metrics through the door (see the slice-4 card comms /
dispatch outcome for the diff).
