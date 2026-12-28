# Dispatch outcome — vi-cost-model-realistic

## What changed

The constant half of the spec was already on master: commit `f93b5d49d02`
(OPS-3297, PR #478) had already set `COST_RATES = (0.0015, 0.0030, 0.0040)`
and `BASE_COST = 0.0030` in `scripts/vi-evaluate.py:81-82`. What was still
missing — and is what this dispatch shipped (commit `bdf13b036d6`):

- `scripts/vi-evaluate.py`
  - `write_report()` cost-sensitivity table was hardcoded to `net @0.15%` /
    `net @0.30%` columns and key `"0.0015"` — now renders one column per
    `COST_RATES` entry (0.15/0.30/0.40%) so the new 0.40% rate is visible.
  - New `--rescore <vi-eval-*.json>` mode + `rescore_payload()`: recomputes
    the cost-dependent fields of a saved report (net CAGR/excess per rate,
    full stats layer — bootstrap CIs, paired tests, PSR/DSR — all at
    `BASE_COST`) from the payload's `raw_series`, with no data refetch.
    IC/quantile fields are cost-independent and carried over unchanged.
- Regenerated report: `docs/reports/vi-eval-2026-12-28.{json,md}` —
  produced by `--rescore` of the 2026-12-16 payload. Header now reads
  "Scoreboard (ranked by net excess CAGR @ 0.30% round-trip cost)" and the
  stats section says "@0.30% cost". Same score window/data as the 12-16
  run; only cost-dependent numbers moved (e.g. vi-v1 excess net
  +6.7% -> +6.6%, random-control +1.8% -> +1.3%).
- Consumers that hardcoded the `"0.0015"` net key now read the payload's
  `base_cost` (fallback `"0.0015"` for old payloads):
  - `scripts/vi-observer.py` (results text + LLM prompt cost label)
  - `scripts/vi-eval-feedback.py` (`_ranked` takes the payload)
  - `scripts/board/trading-verdicts-index.py` (metric labels now
    `excess_net@<base_cost>%`)

## Result / verification

- `python3 scripts/vi-evaluate.py --rescore docs/reports/vi-eval-2026-12-16.json`
  writes `docs/reports/vi-eval-2026-12-28.{json,md}`; `base_cost: 0.003`,
  `cost_rates: [0.0015, 0.003, 0.004]`, `stats_meta.cost_basis: 0.003`.
- `python3 scripts/vi-eval-feedback.py --dry-run` → rc=0;
  `python3 scripts/vi-observer.py --dry-run` prints prompt with
  "net of 0.30% round-trip cost" and base-cost excess values.
- All four edited scripts pass `py_compile`.
- Untouched per constraints: `vi-score.py` gate/selection, `vi-paper.py`
  selector/`COST_RT`, historical ledger, and the 12-16 report files
  (kept as history; the 12-28 file is the corrected-cost view of the
  same window).

## Notes

- The rescore is deterministic arithmetic on the saved `raw_series` —
  identical to what a fresh full run would produce for the cost columns,
  without refetching Yahoo data (no cache exists in dispatch worktrees).
- `scripts/trading/exploration-catalog.py` still lists this card's
  next_action as "align BASE_COST" — catalog text, left as-is.

spec_coverage:
  - item: "raise BASE_COST to 0.0030 and add 0.0040 to COST_RATES"
    status: done
    note: already on master via OPS-3297 (vi-evaluate.py:81-82); verified, no change needed
  - item: "regenerate the vi-eval report table; state the cost assumption in the header"
    status: done
    note: docs/reports/vi-eval-2026-12-28.{json,md} via new --rescore mode; header '@ 0.30% round-trip cost'
  - item: "acceptance: BASE_COST >= 0.0030; next report shows net excess at realistic rate, header matches constant"
    status: done
    note: BASE_COST=0.0030; report header/scoreboard/stats all derive from BASE_COST
  - item: "constraints: advisory only — no vi-score/vi-paper/ledger changes"
    status: done
    note: only vi-evaluate.py + report consumers touched; vi-paper.py/vi-score.py untouched

lessons:
  - vi-eval report JSONs carry raw_series (per-period port/bench + turnover), so cost-model changes can be rescored offline via --rescore — no Yahoo refetch needed.
  - write_report's cost-sensitivity table was hardcoded to two columns; it now iterates COST_RATES — check for other hardcoded rate keys when COST_RATES changes.
  - Several consumers (vi-observer, vi-eval-feedback, trading-verdicts-index) hardcoded the "0.0015" net key; they now read payload base_cost with fallback.
