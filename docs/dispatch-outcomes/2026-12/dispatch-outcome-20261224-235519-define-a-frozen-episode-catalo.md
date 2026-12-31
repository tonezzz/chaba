# Dispatch outcome — trading-stress-puzzle-replay-suite (OPS-2715)

Built the reusable stress-puzzle suite: frozen episode catalog +
position-tape replay harness + required scorecard section +
meta-policy phase-3 contract. Commit `bb0f1354784` on
`dispatch/20261224-235519-define-a-frozen-episode-catalo` (9 files,
+21606/−2). No push (per dispatch rails).

## What changed

- `experiments/trading-strategy-eval/stress-episodes.json` — NEW,
  `stress-episode-catalog/v1` frozen catalog: 6 episodes with window
  bounds, expected regime labels (OPS-2712 phase-1 vocabulary:
  risk-on/risk-off/chop/crisis), benchmark stats (ret/maxDD/vol/
  worst-day per benchmark), and `set_pit_stocks` panel stats
  (EW index ret/maxDD, median name ret, breadth-%-underwater at end
  and at EW trough) for the three SET episodes.
- `experiments/trading-strategy-eval/stress_replay.py` — NEW harness:
  `build-catalog` (recomputes stats into the JSON) and `replay`
  (tape×episode metrics) subcommands; `stress_sections()` importable
  for score_wave1. Liberal tape format: `date` + `eq`/`nav`/`ret`
  column; optional `turnover_bps`/`turnover`/`to_long`+`to_short`,
  `invested`/`pos`/`n_hold` exposure, `regime`/`regime_up` label.
- `experiments/trading-strategy-eval/scorecard-schema.json` —
  `stress_episodes` added to strategy `required` + full sub-schema.
- `experiments/trading-strategy-eval/score_wave1.py` — emits
  `stress_episodes` per strategy every run; tape resolution =
  `--stress-tape-map` > registry `stress_tape` > outdir ledger
  (primary universe preferred); `validate_scorecard` requires the key.
- `experiments/trading-strategy-eval/strategy-registry.json` —
  `stress_tape` pointer added for sector-mom12.
- `docs/reports/trading-strategy-eval/stress-replay-2026-12-24.{json,md}`
  — baseline replay of ALL 86 committed candidate tapes.
- `docs/kb/stress-episode-replay.md` — runbook (artifacts, episodes,
  tape format, metrics, usage, meta-policy contract, baseline findings).
- `docs/ssot/jobs/trading/2026-12-24-stress-episode-replay-suite.yml` —
  infra/decision trail.

## Episodes (frozen)

| id | window | bench | key stats |
|---|---|---|---|
| covid-2020-crash | 2020-02-03→04-30 | spx | SPX maxDD −33.9%, vol 62%; SET −33.5% |
| bear-2022 | 2022-01-01→12-30 | spx | SPX maxDD −25.4% grind; SET ~flat (−10.5% dd) |
| china-deval-2015 | 2015-08-03→2016-02-29 | spx+sse+set | SSE maxDD −33.5% (Jan-16 breaker); SET −15.1% |
| set-2014-coup | 2013-11-01→2014-07-31 | set+panel | SET maxDD −14.7% trough 2014-01-03 (pre-coup); panel EW −15.3%, 87% names underwater at trough |
| set-2020-covid | 2020-02-24→06-30 | set+panel | SET maxDD −28.8%; panel EW −31.5%, 97.5% underwater at trough |
| set-2024-25-political | 2024-08-01→2025-09-30 | set+panel | SET maxDD −28.9% trough 2025-06-23; panel EW −35.3%, median name −18.4% |

Note: SET's 2014 drawdown concentrated PRE-coup (Nov-2013→Jan-2014
protest crisis); index rallied through the May-22 coup itself — the
window captures crisis→coup→relief-rally, which is the honest stress
shape. 2024-25 window mixes political + Apr-2025 tariff drivers
(documented in `regime_note`).

## Harness metrics (per tape × episode)

`net_ret_pct`, `maxdd_pct` (wealth vs last mark before window.start),
`turnover_pct` (Σ per-period turnover fractions), `regime_flips`
(whipsaw count; `exposure_flips` fallback), `bench_corr` (Pearson vs
primary benchmark in-window), `coverage`/`status` (`no-coverage` when
tape doesn't span the window — expected for later-born strategies).

## Verification

- `build-catalog` regenerated stats cleanly (panel breadth fixed
  during dev: normalized marks are ~1.0, threshold is `<1.0`).
- `replay` over 86 tapes: 4.7s total, all `ok`.
- `score_wave1.py` full run to /tmp: emits `stress_episodes` for
  mai-dual-momentum (outdir ledger) + sector-mom12 (registry
  stress_tape); `validate_scorecard` passes.
- Headline baseline findings (in KB + report): regime6m-gated books
  flat through BOTH covid windows (0 dd/turnover/flips — gate worked);
  always-long baskets show the predicted failure mode —
  liquidity-gated-momentum bench_corr 0.89–0.92 to SET inside
  set-2020-covid, neglect-liquidity maxDD −33.7%; MAI sat out covid
  entirely.

## spec_coverage

- item: "Define a frozen episode catalog (JSON): 2020-02/03 COVID crash, 2022 bear leg, 2015 China deval, SET-specific stress windows (extract from set_pit_stocks panel — e.g. 2014 coup, 2020 crash, 2024-25 political volatility)"
  status: done
  note: stress-episodes.json — 6 episodes exactly as spec'd; SET windows carry set_pit_stocks panel stats (EW idx, breadth, median name)
- item: "For each episode: window bounds, expected regime labels, benchmark stats"
  status: done
  note: every episode has window{start,end}, expected_regime_labels, benchmark_stats per benchmark id
- item: "Harness replays any candidate's position tape through each episode and reports: net return, maxDD, turnover, regime-label flips (whipsaw count), correlation-to-benchmark inside episode"
  status: done
  note: stress_replay.py replay mode; verified on all 86 committed tapes (stress-replay-2026-12-24.json)
- item: "Wire as a required section in the scorecard schema for new variants"
  status: done
  note: scorecard-schema.json requires stress_episodes; score_wave1.py emits it every run (verified end-to-end)
- item: "meta-policy oracle bound (OPS-2712 phase 3) must include per-episode breakdown"
  status: partial
  note: phase-3 oracle bound itself is unimplemented (trading-meta-policy-chess-layer still backlog); delivered the contract — catalog meta_policy_contract block, regime-column tape support for whipsaw counting, KB doc, and a comment on the meta-policy card

## Follow-ups / notes

- Other v1-scorecard producers (mean_reversion_eval.py,
  trendline_eval.py, score_mai_sma200_entry.py) don't emit
  stress_episodes yet — schema requires it going forward; they should
  adopt `stress_replay.stress_sections()` on next regen. Not blocking:
  no CI validates scorecards against the JSON schema today.
- Committed wave1-scorecards.json intentionally NOT regenerated —
  current registry state (neglect-liquidity/liquidity-gated-momentum
  retired) would drop strategies and the artifact carries a
  pit_rescore merge from a specific invocation; next canonical regen
  picks up the section automatically.
- Tapes without a regime column only get `exposure_flips`; meta-policy
  tapes must carry the regime label column for true whipsaw counts.

lessons:
- set_pit_stocks panel starts 2012-05 — pre-2012 episodes can't use it; breadth on normalized marks (close/first_close ~1.0) needs threshold <1.0, not <0.
- SET's May-2014 coup did NOT crash the index — the stress was the pre-coup protest crisis (trough 2014-01-03); episode windows should be validated against the panel, not event dates.
- Ledger turnover units differ per family: turnover_bps (÷1e4), turnover fraction, and to_long+to_short — the harness handles all three.
- pandas 3.x: Series has no .to_series(); pass DatetimeIndex-or-Series agnostically when inferring freq.
- score_wave1.py now scores only wave_1 + paper_summary strategies (basket gods retired 2026-12-14); regenerating wave1-scorecards.json drops them — don't regen blindly, the artifact has a pit_rescore merge.
