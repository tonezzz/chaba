# Dispatch outcome — vi-score-reweight-evidence-based (2026-12-15)

## What changed

- `scripts/vi-evaluate.py`: added `component_weights` support to
  `two_level` strategy specs (`_component_weights` helper; explicit
  comp->weight map, zero/negative entries drop the component,
  malformed entries skipped). Existing `drop_components` behavior
  unchanged.
- `skills/vi-reweight-b.yml` (new): card option (b) — valuation 30 /
  owner 20 / balance_sheet 20 / moat 15 / profitability 15 /
  consistency 0.
- `skills/vi-no-consistency.yml` (new): vi-v1 minus consistency only
  (the slice-2 CI-negative pillar).
- `docs/kb/skill-gym.md`: documented the new spec key.
- `docs/reports/vi-eval-cand-2026-12-15.{json,md}`: full harness re-run
  (17 strategies) on tony-dell caches via temp root `/tmp/vi-eval-cand`
  (live checkout untouched) — tuning window 10 dates
  (2022-06-30..2024-09-30); sealed tail untouched per slice-5 protocol.
- `docs/reports/vi-reweight-eval-2026-12-15.md`: findings + gate
  verdict + survivorship analysis + recommendation.
- `evals/opencode-lane/out/vi-score-reweight-evidence-based.json`:
  lane artifact summary (gitignored path, on disk).

## Result

Gate check (margin-over-random, slice-2 bootstrap CI lower bound > 0,
tuning window):

- `vi-v1-no-quality` (option a): excess +10.6%/yr, CI [+5.9,+15.4],
  vs-random diff CI [+0.6,+16.2] — **PASSES, only candidate that does**.
- `skill-vi-reweight-b` (option b): best IC12 (0.239) but excess +9.0%,
  vs-random CI [-0.4,+13.8] — **FAILS the gate**.
- `skill-vi-no-consistency`: +9.9%, vs-random CI [-0.3,+16.0] —
  marginal fail (p5 −0.3%).
- dividend-owner survivorship: NOT an artifact. Bench channel
  understates excess ~2pp (delisted names were mostly bad outcomes);
  pick-channel residual bounded ~1–3pp by
  `edge-exhaust/pit-universe-delisted-2026-12-15.md`; component ICs
  (owner 0.226→0.220, div_yield_ttm 0.264→0.245) corroborate.

Recommendation recorded in the report: adopt option (a)
vi-v1-no-quality weights as production candidate; cutover still gated
on sealed-OOS (monthly job) + vi-paper quarters. No production scoring
changed.

## How to verify

- Re-run: on tony-dell, copy `scripts/{vi-evaluate,vi-backtest,vi-score,candle-backtest}.py`
  + `skills/` into a temp root with `data -> ~/CascadeProjects/chaba/data`
  symlink, then `python3 scripts/vi-evaluate.py --out-prefix <name>`.
  Panel cache makes it ~1 min. Do NOT use `--limit` against the shared
  data dir — it rebuilds and overwrites `data/vi-eval/panel-th.json`
  with a partial panel.
- Reports: `docs/reports/vi-reweight-eval-2026-12-15.md`,
  `docs/reports/vi-eval-cand-2026-12-15.md`.

lessons:
- vi-evaluate sealed window: any run now evaluates only the pre-2024-12-31
  tuning tail (10 dates); the 12-14 scoreboard's 18 dates are partly
  sealed — compare candidates within one run, not across reports.
- `--limit` smoke runs rewrite the shared `data/vi-eval/panel-th.json`
  cache with a partial-universe panel — use a copied/symlinked-elsewhere
  data dir for smoke tests on the job host.
- Running eval variants on tony-dell without touching the live checkout:
  temp root + `data` symlink to `~/CascadeProjects/chaba/data` works;
  only 4 scripts needed (vi-evaluate, vi-backtest, vi-score,
  candle-backtest).
