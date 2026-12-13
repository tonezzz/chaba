# VI paper replay — ablation decomposition (OPS-2327)

Card OPS-2327. Follow-up to OPS-2308 (`vi-paper-replay-2026-12-13.md`).

> **CORRECTION (2026-12-13, second pass):** the first version of this
> report — and the OPS-2308 replay it follows — used the backtest's
> `bench_*` fields as the benchmark. Those fields pool TH+US obs into
> ONE mixed-universe mean (vi-backtest.py `by_date_vals` iterates all
> per_sym names regardless of region). Against that inflated benchmark
> the TH rule looked like −22.6pp underperformance. With a
> **region-correct benchmark** (EW mean fwd_3 over same-region obs)
> the picture inverts: the live rule **beats** its TH universe by
> **+19.7pp** and its US universe by **+23.4pp**. All excess numbers
> below are vs the corrected regional benchmark; variant total
> returns are unchanged (the sim never used bench_*).

Method: `scripts/vi-paper-replay.py --region {TH,US}` with
`--gate-score`, `--no-mos`, `--force-quintile`, `--cap-n`,
`--neutral-comp <component>`, `--neutral-owner`. `--neutral-comp`
re-scores with that component at neutral 0.5
(`score' = total + w·(0.5 − c_k)`).

## TH results (bench = EW TH scored universe, +26.4% total)

| variant | totalRet | excess vs TH bench | avgN | selFwd/qtr |
|---|---|---|---|---|
| **cap-n=6** | +62.3% | **+35.9pp** | 5.8 | +3.37% |
| neutral-owner | +58.5% | +32.1pp | 8.8 | +3.27% |
| gate-score=50 | +57.7% | +31.3pp | 8.3 | +3.21% |
| nc-owner_alignment →0.5 | +55.8% | +29.4pp | 10.8 | +3.08% |
| nc-valuation →0.5 | +55.8% | +29.4pp | 13.4 | +3.21% |
| gate-score=70 | +54.6% | +28.2pp | 13.4 | +3.15% |
| nc-balance_sheet →0.5 | +49.6% | +23.2pp | 7.8 | +2.86% |
| nc-profitability →0.5 | +47.3% | +21.0pp | 10.1 | +2.81% |
| **baseline (live rule)** | +46.1% | **+19.7pp** | 7.4 | +2.70% |
| nc-moat_proxies →0.5 | +45.4% | +19.0pp | 7.1 | +2.70% |
| no-mos | +36.4% | +10.0pp | 31.6 | +2.30% |
| force-quintile | +32.4% | +6.0pp | 15.8 | +2.17% |
| nc-earnings_consistency →0.5 | +31.6% | +5.3pp | 8.2 | +2.24% |

bench (EW TH scored universe, gross): +26.4% total, selFwd +3.28%/qtr
(corrected — first pass used the mixed TH+US bench at +68.7%).

## US results (bench = EW US scored universe, +109.1% total)

| variant | totalRet | excess vs US bench |
|---|---|---|
| **baseline (live rule)** | +132.5% | **+23.4pp** |
| cap-n=6 | +122.0% | +12.9pp |
| force-quintile | +104.1% | −5.0pp |

US caveats: no owner-snapshot fields (partially neutral owner
component), US_TICKERS = today's ~89 large caps (harsher
survivorship), USD returns, same 0.4% cost assumption.

## Reading (corrected)

**The gate works in both markets.** Baseline beats its regional
universe by ~+20pp in TH and ~+23pp in US. The directional ablation
findings from pass 1 all survive the benchmark fix:

- **Gate > ranking**: TH quintile-only drops to +6.0pp excess (gate
  adds ~14pp); US quintile goes NEGATIVE (−5.0pp vs +23.4pp).
- **MOS leg helps**: no-mos falls to +10.0pp (avgN balloons to 31.6).
- **earnings_consistency is protective**: neutralizing it is the
  worst TH variant (+5.3pp, barely above quintile).
- **owner+valuation legs still the drag**: neutralizing either
  recovers ~10pp vs baseline (+29.4 vs +19.7) — direction unchanged,
  everything just shifted up ~42pp with the corrected bench.
- **cap-n=6 best in TH** (+35.9pp, selFwd +3.37% ≈ universe) but
  WORSE than uncapped in US (+12.9 vs +23.4pp) — concentration helps
  TH, hurts US. Live shadows arbitrate.
- **Threshold still noise**: 50/60/70 → +31.3/+19.7/+28.2, non-
  monotonic, don't tune on this sample.

## Sub-period stability (corrected bench)

| variant | H1 2022-06→2024-06 vs bench | H2 2024-06→2026-09 vs bench |
|---|---|---|
| TH baseline | +0.8pp | +3.8pp |
| TH cap6 | +6.6pp | +11.0pp |
| TH quintile | +3.2pp | **−13.0pp** |
| TH neutral-owner | −1.4pp | +19.7pp |
| US baseline | +3.1pp | +1.4pp |

The gate's protective value concentrates in the RECENT regime: TH
quintile collapses to −13pp in H2 while the gated book stays +3.8pp —
the absolute gate is doing real work now. TH baseline is positive in
BOTH halves (the pass-1 "H1 disaster" was the mixed-bench artifact).

## Verdict

Pass-1 conclusion ("rule underperforms its universe") was a
benchmark-composition bug, now corrected: **the rule beats its
regional universe in both TH and US**, and the ablation directions
(gate>MOS>consistency protective; owner+valuation drag; cap6 helps
TH/hurts US) are unchanged. The shadow variants shipped in
`06b2fdc3e48`/`5a9a1bdb5df` remain the right live test — with the
corrected expectation that they should be tracking a rule that
already shows historical edge.

## Caveats

Same as OPS-2308 report: survivorship-biased universe (flatters both
legs — relative verdict robust), obs-universe selection bias,
current-snapshot owner fields (TH only; US has none), fwd_3≈quarter
edge, PIT approximations disclosed in `vi-paper-replay.py` docstring,
region-correct obs-universe benchmark (slightly narrower than all
per_sym names). 13 variants × 17 quarters — signs robust, pp
directional. The backtest's own `bench_*` fields remain mixed-region
— flagged for a separate fix.
