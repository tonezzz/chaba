# TRL Scoreboard — 2026-12-22

Card `trl-scoreboard-page` (KNB-2600) · program `trading-lifecycle-program` · mode apply

Sources: stage artifacts `docs/reports/trading-lifecycle/*/stage-*.json` · `experiments/trading-strategy-eval/strategy-registry.json` · board card states (board-api)

Regenerate: `python3 scripts/trading/trl-scoreboard.py --apply` · machine copy: `docs/reports/trading-lifecycle/scoreboard-2026-12-22.json`

**3 strategies** with TRL artifacts (PAPER=1, VERDICT=2) · 20 registry entries without artifacts · 3 cards awaiting stage-0

## Funnel — every strategy x stage (stage desc)

| strategy | family | registry | stage | verdict | gate | sharpe/excess/IC | cost-verdict | pit-verdict | paper-age | days-in-stage | card | artifact |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `sector-mom12` | — | incubate-paper | PAPER (s7) | marginal | hold | 0.56 / +248.5pp / — | pass·v2 | pass | 1d | 7 | `edge-exhaust-sector-mom12-pit` · in-progress | `docs/reports/trading-lifecycle/edge-exhaust-sector-mom12-pit/stage-7.json` |
| `candlestick-pattern-reversals` | — | reject | VERDICT (s6) | dead | terminal | — / — / — | — | — | — | 7 | `edge-exhaust-candlestick-screen` · terminal | `docs/reports/trading-lifecycle/edge-exhaust-candlestick-screen/stage-6.json` |
| `stock-mom6` | — | dead | VERDICT (s6) | dead | terminal | 0.22 / +5.3pp / — | — | — | — | 7 | `edge-exhaust-mom6-pit-verify` · terminal | `docs/reports/trading-lifecycle/edge-exhaust-mom6-pit-verify/stage-6.json` |

gate `→sN` = frontier exit gate passed, stage N owed (→LIVE = human promotion gate) · `hold` = gate blocked (e.g. paper clock, missing metrics) · `terminal` = dead/finished · `rework` = verdict fail · `·marginal` = cost-gate downgrade (screen-only cost model)
paper-age = `paper_oos_days` metric when present, else days since the stage-7 artifact · sharpe/excess/IC = first numeric hit scanning artifacts highest-stage first (paths in `scripts/trading/trl-scoreboard.py`)

## Registry without TRL artifacts (20)

Pre-TRL entries — `status` is the registry's own lifecycle (candidate → incubate-paper → live; dead/retire/reject terminal).

| strategy | name | status | reason | registered | wave |
|---|---|---|---|---|---|
| `mai-dual-momentum-sma200-entry` | MAI Dual-Momentum + SMA200 Entry Gate | candidate | — | 2026-12-19 | — |
| `mai-ord100-flat` | MAI Ordinal '100' Flat Overlay -> PIT Small-Cap Basket | candidate | edge-exhaust basket eval 2026-12-15: +182.1%/SR 0.80 @1x cost vs +7.6%/0.13 always-long and +18.6%/0.25 dual-mom on the same PIT basket — but in-sample same-regime transfer, not true OOS; forward paper ledger accumulating since 2026-12-19 (set-ord100-paper job). Promote only on forward evidence. | 2026-12-19 | — |
| `sector-mom12-ls` | SET Sector Momentum 12m Dollar-Neutral LS + Regime Gate | candidate | evaluated-insample v1 (OPS-2602) + v2 execution-realistic rerun 2026-12-18 (OPS-2621): rule-complete (cover-on-demotion, real SBL borrow, CA-exclusion) but Sharpe now ~par with LO (0.53 vs 0.55); maxDD still ~16pp better. Forward OOS via new mark-only LS ledger is the arbiter - do not promote on in-sample. | 2026-12-15 | — |
| `session-intraday` | Session/Intraday God (H0) | candidate | eval1 2026-12-15 + gap-fade revival 2026-12-18 both rejected at cost; baseline CAND-1 breadth-conditioned pm tilt remains the only incubate sub-signal | 2026-12-14 | — |
| `trend-donchian` | Trendline God T1 — Donchian Channel Breakout (indexes + top-liquidity PIT basket) | candidate | phase-1 scored 2026-12-19: verdict INCUBATE-FORWARD (weak) — not falsified but no demonstrated excess (all 18 tradeable cells NW-t<0 vs own bench; systematic ~40-60% maxDD reduction; best tradeable Sharpe 0.31 ~= bench; idx-mai legs strong but untradable; basket oracle median episode negative). Phase-2 2026-12-19 sensitivities RESOLVED: decile cohort statistically identical to quintile (best n120-low20 +24.5%/NWt-0.10/DSR0.009); pre-2016 index window confirms mechanism (all 6 idx-mai cells positive, 2 clearing DSR>=0.95 — untradable) while every set50/set100 cell keeps NWt<0. Verdict unchanged. Forward holdout 2026-12-19->2027-06-30 accrues by retrospective re-score; no paper-ledger job justified yet | 2026-12-19 | 2 |
| `trend-donchian-index` | Trendline God T4 — Donchian Channel Breakout, index-only variant of T1 | candidate | phase-1 scored 2026-12-19 via shared T1 index cells (+0 trials): verdict INCUBATE-FORWARD (inherits trend-donchian) — index legs are signal-quality/benchmark expressions, not independently tradable; no separate paper path. Phase-2 2026-12-19: pre-2016 sensitivity resolved on the shared index cells — verdict inherits T1 unchanged | 2026-12-19 | 2 |
| `trend-pivot-trendline` | Trendline God T3 — Pivot-Trendline Break/Retest (PHASE-2 GATED) | candidate | phase-2 scored 2026-12-19 (gate met: phase-1 T1 INCUBATE-FORWARD not-falsified + OPS-2708 donchian-overlay incubate-forward cells on same frozen T1 machinery): verdict INCUBATE-FORWARD (weak) — not falsified (positive net all 3 index legs, maxDD -7..-11pp vs bench, strongest MAI signal in family: idx-mai +101.8%/Sharpe0.73/NWt+3.25 untradable) but no demonstrated excess on tradeable expressions (idx-set50/100 NWt -0.47/-0.34, Sharpe 0.15-0.16, DSR<=0.003). Forward holdout 2026-12-19->2027-06-30 accrues by retrospective re-score; retest entry remains a declared variant (+3 if ever scored, new registration first) | 2026-12-19 | 2 |
| `donchian-overlay` | Donchian Trend Flat-Gate Overlay on Incubate-Paper Books (sector-mom12, mai-dual-momentum) | incubate-paper | scored 2026-12-19 (card trading-donchian-overlay-on-incubate-books): 8 cells, verdicts 4 incubate-forward / 4 reject / 0 candidate. Hypothesis PARTIALLY confirmed on the idx-set100 gate only: mark-only + basket-n55 keep 62-81% of return while cutting maxDD 14-17pp and lifting Sharpe +0.05-0.07 (mark-only h2 flips +18.5%/+22.7% vs base -3.7%); n55 dominates n120 throughout. idx-mai gate REJECTED (redundant on self-timing dual-mom, Sharpe down); O3 per-name cohort Donchian reject (degenerate -1.73% incumbent, NW-t insignificant). O3 ran under a broader promise rule than the registered >=90%/10pp trigger — deviation flagged in scorecard JSON o3 block. Evidence: docs/reports/trading-strategy-eval/donchian-overlay-2026-12-19.{md,json} | 2026-12-19 | 2 |
| `mai-dual-momentum` | MAI Dual-Momentum God | incubate-paper | — | 2026-12-14 | 1 |
| `vi-quality-value` | VI Quality-Value God (TH paper book, v1abs selector) | incubate-paper | evaluated-insample-PIT; forward OOS accumulating via vi-paper-ledger | 2026-12-13 | 2 |
| `mean-reversion` | Mean-Reversion God (SET100 PIT z-score fade) | dead | evaluated-reject | — | 2 |
| `stock-dualmom` | Stock-Level Dual Momentum Basket | dead | p-it-artifact | — | — |
| `stock-trend` | Stock-Level Trend Basket | dead | p-it-artifact | — | — |
| `liquidity-gated-momentum` | Liquidity-Gated Momentum God | retire | — | 2026-12-14 | 1 |
| `neglect-liquidity` | Neglect/Liquidity God | retire | — | 2026-12-14 | 1 |
| `donchian-overlay-ext` | Donchian Trend Flat-Gate Overlay — Book Extensions (sector-mom12-ls, vi-quality-value, gold) | reject | scored 2026-12-19 (card trading-donchian-overlay-book-extensions): 10 cells, verdicts 0 candidate / 0 incubate-forward / 10 reject. The idx-set100 Donchian gate's edge does NOT generalize beyond the long-only sector-mom12 expression: X1 LS book keeps 66-72% return but DD improves only 5.7pp (n120) or worsens -3.7pp (n55) at 28-34% return cost; X2 VI quarterly flat-skip is degenerate-negative (gated -16.0% vs base -1.3%, 13/18 quarters flat, n120/n55 gate states identical at all 18 decision dates); X3 gold both-directions fail hard — gate-long-only keeps 22-31% of B&H return, gate-as-overlay turns the +28.9k THB base book into -1.0k THB (n120) / +7.9k (n55) and the +40.3k sm2 book into +2.8k/+16.0k — consistent with the mtf regime-map finding that gold edge concentrates counter-trend. No combined-book next experiment warranted. Evidence: docs/reports/trading-strategy-eval/donchian-overlay-ext-2026-12-19.{md,json} | 2026-12-19 | 2 |
| `global-overnight-overlay` | Global Overnight Overlay (bovespa/msci_em/ftse composite confirmation on sector-mom12) | reject | wave-2 tournament 2026-12-19 (trading-wave2-replacement-god-tournament): rejected as a standalone God candidate — in-sample overlay shows no return edge vs its own base (+206.9%/Sharpe 0.53/maxDD -35.6% vs +358.3%/0.55/-44.1%) and only ~8pp drawdown improvement; the 98 vetoed months averaged +0.93%/month FOR the book. The daily lead-lag edge (bovespa/msci_em/ftse ~26-40bps next-day on SET) does not transfer to the monthly gate. Survives only as a mark-only overlay variant on sector-mom12 under forward paper — never a God slot. | 2026-12-14 | 2 |
| `god-pit-liquidity-premium` | PIT-Native Liquidity Premium God (all listed SET names) | reject | — | 2026-12-15 | — |
| `set-daily-gainer-ls` | SET Daily-Gainer Continuation-vs-Deadcat LS + Regime Gate | reject | v2 realism tests (OPS-2638): borrow coverage 38.6-46.8% <50% bar; borrow-masked tradeable sim net Sharpe -0.10..+0.33; pooled volume filter destroys the edge; dead-cat cohort = least-borrowable names carries the edge | 2026-12-15 | 2 |
| `trend-regression-channel` | Trendline God T2 — OLS Regression Channel Pullback-to-Mean | reject | phase-1 scored 2026-12-19: verdict REJECT — falsified on every tradeable expression (net -38.7%/-29.2% set50, -34.6%/-19.4% set100, -31.7%/+4.3% basket-ew; whipsaw churn 69-87 RT/expression on L20; NW-t -1.71..-0.49; DSR=0). Phase-2 2026-12-19 sensitivities scored for completeness (all-candidates directive): decile basket L60 +42.0%/NWt+0.17/DSR0.023 is the only non-falsified print — single post-hoc cell, noise-level stats, does NOT change reject; pre-2016 index legs remain falsified on tradeable expressions (set100 L60 -33.7%). Economic falsification, not contract failure — do not re-test L{20,60} pullback variants without a new edge hypothesis (new card) | 2026-12-19 | 2 |

## Intake — board cards not yet in the funnel

- awaiting stage-0 entry: **3**
  - `trading-meta-policy-chess-layer` (backlog, 3d)
  - `trading-pairs-hedged-groups-explore` (backlog, 3d)
  - `trading-shared-purged-wf-harness` (backlog, 3d)
- done pre-TRL (legacy, no artifacts): **26**
- infra/program cards excluded from funnel math: **49**
