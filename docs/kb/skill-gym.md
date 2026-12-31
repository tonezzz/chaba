# skill-gym — trading skill registry + eval door

**Status:** slices 4+5 live (cards `skill-gym-slice4-skill-registry-eval-door`,
`skill-gym-slice5-sealed-oos`; parent
`trading-skill-gym-tools-for-clawbot-herm-2eef71` / DEV-2430;
Tony approved test-harness-first + TH scope 2026-12-14).

The gym lets agents (clawbot, hermes, devin, …) submit a trading
"skill" — a declarative strategy spec — and get back a verdict from
the same metrics contract the monthly scoreboard uses
(`scripts/trading/vi/vi-evaluate.py`, `docs/reports/vi-eval-*.json`).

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
  # two_level mode instead uses: v2: true|false, drop_components: [...],
  #   or component_weights: {comp: weight} — explicit component weights
  #   (added 2026-12-15 for vi-score-reweight-evidence-based; zero/negative
  #   weights drop the component, missing comps renormalize like drop)
  # optional modifiers (added 2026-12-16, any kind):
  #   regime: {field: mom_6_1, agg: median|mean|frac_pos,
  #            op: gt|ge|lt|le, value: 0}
  #     per-date market gate — cross-sectional aggregate of a panel
  #     field; failing dates emit NO signals (flat/cash that period).
  #     This is the regime-conditioning primitive (e.g. momentum only
  #     when median mom_6_1 > 0). Gate pass counts land in the result
  #     warnings; a gate that passes zero dates = insufficient-data.
  #   products: [{a: qual, b: mom_6_1, weight: 1,
  #               dir_a: +1, dir_b: +1, combine: mul|agree}]
  #     rank_combo flat mode ONLY — interaction terms. Each factor is
  #     percentile-ranked cross-sectionally (dir overrides the metric
  #     direction, default +1); combine=mul is the product of ranks,
  #     agree is P(same side) = ra*rb+(1-ra)(1-rb); the raw value is
  #     re-ranked per date so terms mix on the same (0,1] scale.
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
  `scripts/trading/vi/vi-evaluate.py` reads `skills/*.yml` and merges them into
  the strategy set under the `skill-<id>` namespace, so a skill can
  never shadow the 13 builtins. The monthly `vi-eval` job picks up new
  skills automatically; a malformed file is skipped with a stderr
  warning (it cannot kill the scoreboard). `--no-skills` restores
  builtin-only runs; `--strategy skill-<id>` targets one skill.
- **Sealed window** — the trailing 8 quarterly score dates
  (`SEAL_QUARTERS`, currently 2024-12-31..2026-09-30) are the sealed
  OOS holdout. Every run evaluates them separately from the tuning
  window; only the monthly job's sealed pass produces verdicts (see
  "Sealed window protocol" below). `--sealed-from YYYY-MM-DD` moves
  the boundary; `--sealed` forces a sealed pass on the job host.
- **Eval door** — `scripts/trading/vi/vi-skill-eval.py --skill <file.yml>` is the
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
3. **regime slices / multi-window bootstrap** — later rungs.
4. **sealed-OOS** — the monthly job evaluates the sealed window
   (slice 5, live). Agents never run it; the door reads the job's
   verdict artifact for the acceptance gate.

## Sealed window protocol (slice 5 — DEV-2430)

Anti-overfit layer: agents tune on pre-seal data; the sealed tail is
scored honestly, once a month, by the job — and its verdicts never
leave the job host.

- **Boundary** — `SEAL_QUARTERS = 8` in `scripts/trading/vi/vi-evaluate.py`; the
  sealed window is the last 8 quarterly score dates before
  `SCORE_END` (currently 2024-12-31..2026-09-30). `--sealed-from
  YYYY-MM-DD` overrides it (both `vi-evaluate.py` and
  `vi-skill-eval.py`) but may only move the boundary EARLIER — a
  later date would unseal the holdout, so it is ignored with a
  warning; unsealing is a code change, not a flag. The door always
  restricts screen + walk-forward to the pre-seal "tuning" dates, so
  a skill can never be screened on sealed data.
- **Who writes** — only `vi-eval-refresh.service` (monthly, 16th
  07:30 Asia/Bangkok on tony-dell). The script auto-detects the unit
  via `/proc/self/cgroup` — no ExecStart change, no secret. A manual
  `vi-evaluate.py --sealed` on the job host is allowed for debugging
  and is audit-logged the same way; anywhere else it produces only
  job-local artifacts that die with the checkout. `--sealed` is
  skipped for `--limit` smoke runs.
- **Where verdicts live** — `data/vi-eval/sealed/sealed-<date>.json`
  on the job host. `data/` is gitignored: sealed verdicts can never be
  committed or pushed, so dispatch/dev sessions structurally cannot
  see them. The committed `docs/reports/vi-eval-<date>.{json,md}` is
  the tuning view only and says so in its header.
- **Audit** — every sealed write (and every sealed-pass failure)
  appends one JSON line to `data/vi-eval/sealed-audit.jsonl`:
  timestamp, host, user, `via` (`job_cgroup`/`cli_flag`), git HEAD,
  window, strategy count, artifact path. Off-job `--sealed` use shows
  up here as `job_cgroup: false`.
- **Consumers** — `scripts/trading/vi/vi-skill-eval.py` reads the newest
  non-partial sealed artifact on the local host for
  `acceptance.sealed_oos`. The sealed bar is the screen bar applied to
  the sealed window: `n_obs >= MIN_OBS` at 3m with no
  INSUFFICIENT-DATA note AND positive 3m IC mean. Hosts without a
  sealed artifact (every dispatch/dev checkout) report
  `sealed_oos.status: "pending"` — `accepted` can only become true on
  the job host after the next monthly run includes the skill.
- **Never** copy sealed artifact contents into cards, reports, or
  chat — that defeats the holdout. `vi-eval-feedback.py` mentions only
  the artifact filename on the board, never numbers.

## Acceptance gate

A skill becomes `accepted` only when **both** hold:

- `dsr >= 0.95` on the protocol ladder (Bailey & López de Prado
  deflated Sharpe vs the expected best-of-N-trials null), AND
- sealed-OOS pass — the screen bar (sufficient 3m observations +
  positive 3m IC mean) on the sealed window, read from the monthly
  job's job-local verdict.

Verdicts: `accepted` = both gates pass; `sealed-fail` = DSR cleared
but the sealed window rejected it; `oos-pending` = DSR cleared,
sealed verdict not yet on this host; `rejected` = DSR below bar;
`insufficient-data` = floors not met; `screen-fail` = stage 1.
`accepted` is only reachable on the job host (tony-dell exec
checkout) where sealed artifacts exist.

## Submit / eval / retrieve (clawbot & hermes workflow)

1. **Submit** — write `skills/<id>.yml` in a dispatch worktree (or ask
   devin/a dispatch to encode it) and land it via the normal card →
   dispatch → merge path. Bump `version` on revisions; never edit a
   skill's `strategy_spec` in place without a version bump — eval
   history is keyed by content, not filename.
2. **Eval** — two doors, same contract:
   - HTTP: `POST /eval` on `vi-skill-eval-door.py` (scripts/, systemd
     unit `vi-skill-eval-door.service` on tony-dell, tailnet bind
     :8791). Body: `{"skill_yml": "<yaml>"}` or `{"skill_id": "<slug>"}`
     or `{"skill_path": "skills/x.yml"}`; optional `screen_dates`,
     `limit`, `timeout_s`. Returns the verdict JSON directly — this is
     the path clawbot/hermes should use (no checkout needed). Single-
     flight (409 when busy); `GET /health` + `GET /skills` for
     discovery. It runs the same stages 1-2 and can never see or emit
     sealed verdicts.
   - CLI: `python3 scripts/trading/vi/vi-skill-eval.py --skill skills/<id>.yml`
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
