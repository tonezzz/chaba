# VI strategy scoreboard — 2026-12-15

**1 of 11 forward-tracked variants ahead of their benchmark; oldest forward window = 42d**

> Mark-only, read-only rollup. In-sample figures carry optimism; forward figures are the honest read. Generated 2026-12-15T12:55:08+07:00 by `scripts/vi-scoreboard.py`.

## 1. Live variants — all tracked books

| book | variant | evidence | window | days | obs | ret % | bench % | excess pp | Sharpe | holdings/status | status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| vi-th | vi-th:book | forward | 2026-12-11 → 2026-12-13 | 2 | 2 | -0.15 | +0.00 | -0.15 | — | 6 positions: AEONTS.BK, BBL.BK, RCL.BK, SIRI.BK, SPALI.BK, T | accumulating |
| vi-th | vi-th:shadow:scorer-v1-cap2 | forward | — | — | — | — | — | — | — | — | pending-seed |
| vi-th | vi-th:shadow:scorer-v2 | forward | — | — | — | — | — | — | — | — | pending-seed |
| vi-th | vi-th:shadow:scorer-v2-cap2 | forward | — | — | — | — | — | — | — | — | pending-seed |
| vi-th | vi-th:shadow:v1-top6 | forward | — | — | — | — | — | — | — | — | pending-seed |
| vi-th | vi-th:shadow:v3-nocheap | forward | — | — | — | — | — | — | — | — | pending-seed |
| vi-th | vi-th:shadow:v3-top6 | forward | — | — | — | — | — | — | — | — | pending-seed |
| vi-us | vi-us:book | forward | 2026-12-14 → 2026-12-14 | 0 | 1 | +0.00 | +0.00 | +0.00 | — | 14 positions: CMCSA, QCOM, INTU, NKE, ACN, ADBE, CRM, MRK… | accumulating |
| set-eval | set-eval:oos | forward | 2026-12-14 → 2026-12-14 | 0 | 1 | +0.00 | +0.00 | +0.00 | — | FLAT | accumulating |
| set-eval | set-eval:oos-liqgate_mom6 | forward | 2026-12-14 → 2026-12-14 | 0 | 1 | +0.00 | +0.00 | +0.00 | — | 0 holdings (flat) | accumulating |
| set-eval | set-eval:oos-mtf-g0 | forward | 2026-12-14 → 2026-12-14 | 0 | 1 | +0.00 | +0.00 | +0.00 | — | FLAT | accumulating |
| set-eval | set-eval:oos_mom6 | forward | 2026-12-14 → 2026-12-14 | 0 | 1 | +0.00 | +0.00 | +0.00 | — | 0 holdings (flat) | accumulating |
| set-eval | set-eval:sector-mom12-oos | forward | — | — | — | — | — | — | — | — | pending-seed |
| set-eval | set-eval:insample | insample | 2015-06-02 → 2026-12-14 | 4213 | 2806 | +75.09 | -67.94 | +143.03 | 0.63 | FLAT | insample-only |
| set-eval | set-eval:insample_dualmom | insample | 2016-01-04 → 2026-12-11 | 3994 | 2659 | -36.34 | +23.18 | -59.52 | -0.17 | KBANK,KCE,KKP,KTB,RATCH,TCAP,TISCO | insample-only |
| set-eval | set-eval:insample_mom6 | insample | 2016-01-04 → 2026-12-14 | 3997 | 2660 | +29.67 | +24.37 | +5.30 | 0.22 | AWC,BANPU,BEM,BJC,CRC,KBANK,KKP,OSP,TCAP,TOP | insample-only |
| set-eval | set-eval:insample_trend | insample | 2016-01-04 → 2026-12-11 | 3994 | 2659 | -19.06 | +23.18 | -42.24 | -0.03 | BANPU,BDMS,BEM,BH,COM7,CPALL,CRC,EGCO,GPSC,KBANK,KCE,KKP,KTB | insample-only |
| set-eval | set-eval:sector_global-overlay_mom12_regime6m_global | insample | 2007-01-31 → 2026-12-11 | 7254 | 239 | +206.88 | +119.56 | +87.32 | 0.53 | ETRON|PETRO|ENERG|BANK|TOURISM | insample-only |
| set-eval | set-eval:sector_sector-mom12_mom12_regime6m | insample | 2007-01-31 → 2026-12-11 | 7254 | 239 | +358.30 | +112.08 | +246.22 | 0.55 | ETRON|PETRO|ENERG|BANK|TOURISM | insample-only |
| gold-eval | gold-eval:oos | forward | 2026-11-02 → 2026-12-14 | 42 | 32 | -8.80 | -6.30 | -2.50 | — | LONG | accumulating |
| gold-eval | gold-eval:oos-hyst | forward | 2026-11-02 → 2026-12-07 | 35 | 26 | -7.57 | -4.31 | -3.26 | — | FLAT | accumulating |
| gold-eval | gold-eval:oos-mtf-verify | forward | 2026-11-02 → 2026-12-11 | 39 | 30 | -7.21 | -4.88 | -2.33 | — | LONG | accumulating |
| gold-eval | gold-eval:oos-sm2t15mh730 | forward | 2026-11-02 → 2026-12-14 | 42 | 32 | -7.09 | -6.30 | -0.79 | — | LONG | accumulating |
| gold-eval | gold-eval:oos-vol | forward | 2026-11-02 → 2026-12-14 | 42 | 32 | -1.11 | -6.30 | +5.19 | — | LONG | accumulating |
| gold-eval | gold-eval:insample | insample | 2015-06-01 → 2026-12-06 | 4206 | 2961 | +293.62 | +225.13 | +68.49 | — | FLAT | insample-only |
| gold-eval | gold-eval:insample-hyst | insample | 2015-06-01 → 2026-12-07 | 4207 | 2996 | +222.28 | +219.94 | +2.34 | — | FLAT | insample-only |
| gold-eval | gold-eval:insample-vol | insample | 2015-06-01 → 2026-12-06 | 4206 | 2961 | +235.95 | +225.13 | +10.82 | — | FLAT | insample-only |

Benchmarks differ per book — see `bench_label` in the JSON. `insufficient forward data` = honest null, not an error.

## 2. In-sample vs out-of-sample — never mixed

### Forward — true OOS / live marks

*rules were NOT fitted on this window*

| variant | window | days | ret % | bench % | excess pp | Sharpe | status |
|---|---|---|---|---|---|---|---|
| vi-th:book | 2026-12-11 → 2026-12-13 | 2 | -0.15 | +0.00 | -0.15 | — | accumulating |
| vi-th:shadow:scorer-v1-cap2 | — | — | — | — | — | — | pending-seed |
| vi-th:shadow:scorer-v2 | — | — | — | — | — | — | pending-seed |
| vi-th:shadow:scorer-v2-cap2 | — | — | — | — | — | — | pending-seed |
| vi-th:shadow:v1-top6 | — | — | — | — | — | — | pending-seed |
| vi-th:shadow:v3-nocheap | — | — | — | — | — | — | pending-seed |
| vi-th:shadow:v3-top6 | — | — | — | — | — | — | pending-seed |
| vi-us:book | 2026-12-14 → 2026-12-14 | 0 | +0.00 | +0.00 | +0.00 | — | accumulating |
| set-eval:oos | 2026-12-14 → 2026-12-14 | 0 | +0.00 | +0.00 | +0.00 | — | accumulating |
| set-eval:oos-liqgate_mom6 | 2026-12-14 → 2026-12-14 | 0 | +0.00 | +0.00 | +0.00 | — | accumulating |
| set-eval:oos-mtf-g0 | 2026-12-14 → 2026-12-14 | 0 | +0.00 | +0.00 | +0.00 | — | accumulating |
| set-eval:oos_mom6 | 2026-12-14 → 2026-12-14 | 0 | +0.00 | +0.00 | +0.00 | — | accumulating |
| gold-eval:oos | 2026-11-02 → 2026-12-14 | 42 | -8.80 | -6.30 | -2.50 | — | accumulating |
| gold-eval:oos-hyst | 2026-11-02 → 2026-12-07 | 35 | -7.57 | -4.31 | -3.26 | — | accumulating |
| gold-eval:oos-mtf-verify | 2026-11-02 → 2026-12-11 | 39 | -7.21 | -4.88 | -2.33 | — | accumulating |
| gold-eval:oos-sm2t15mh730 | 2026-11-02 → 2026-12-14 | 42 | -7.09 | -6.30 | -0.79 | — | accumulating |
| gold-eval:oos-vol | 2026-11-02 → 2026-12-14 | 42 | -1.11 | -6.30 | +5.19 | — | accumulating |
| set-eval:sector-mom12-oos | — | — | — | — | — | — | pending-seed |

### In-sample — selected-in-sample (optimism expected)

*rules were chosen on this window — read with discount*

| variant | window | days | ret % | bench % | excess pp | Sharpe | status |
|---|---|---|---|---|---|---|---|
| set-eval:insample | 2015-06-02 → 2026-12-14 | 4213 | +75.09 | -67.94 | +143.03 | 0.63 | insample-only |
| set-eval:insample_dualmom | 2016-01-04 → 2026-12-11 | 3994 | -36.34 | +23.18 | -59.52 | -0.17 | insample-only |
| set-eval:insample_mom6 | 2016-01-04 → 2026-12-14 | 3997 | +29.67 | +24.37 | +5.30 | 0.22 | insample-only |
| set-eval:insample_trend | 2016-01-04 → 2026-12-11 | 3994 | -19.06 | +23.18 | -42.24 | -0.03 | insample-only |
| set-eval:sector_global-overlay_mom12_regime6m_global | 2007-01-31 → 2026-12-11 | 7254 | +206.88 | +119.56 | +87.32 | 0.53 | insample-only |
| set-eval:sector_sector-mom12_mom12_regime6m | 2007-01-31 → 2026-12-11 | 7254 | +358.30 | +112.08 | +246.22 | 0.55 | insample-only |
| gold-eval:insample | 2015-06-01 → 2026-12-06 | 4206 | +293.62 | +225.13 | +68.49 | — | insample-only |
| gold-eval:insample-hyst | 2015-06-01 → 2026-12-07 | 4207 | +222.28 | +219.94 | +2.34 | — | insample-only |
| gold-eval:insample-vol | 2015-06-01 → 2026-12-06 | 4206 | +235.95 | +225.13 | +10.82 | — | insample-only |

## 3. Verdict calibration

Source: `vi-verdict-report-2026-12-14.json` (generated 2026-12-14T04:01:38.173545+00:00). 2 verdict(s), 2 open watch.

| sym | verdict | verdict date | days | ret→date % | +3/6/12m matured | watch trigger |
|---|---|---|---|---|---|---|
| TOA.BK | watch | 2026-12-13 | 0 | +0.00 | — | price≤14.0 |
| SYNTEC.BK | watch | 2026-12-14 | 0 | +0.00 | — | 7 peer-earnings watchers |

_verdict-to-date returns are adjclose total return vs first bar on/after verdict_date; +3/6/12m horizons mature over time._

## 4. Kill / promotion status

| variant | bar | progress | distance |
|---|---|---|---|
| vi-book-v1 (live) | kill: 2 consecutive refreshes trailing bench OR score-vs-forward Spearman <=0 for 2+ refreshes | trail_streak 0/2, spearman_streak 0/2, status=alive | alive — no kill signal |
| vi-shadow:scorer-v1-cap2 | promote: >=4 refreshes tracked + cum gap >0 + Sharpe not worse + >=3/4 quarters; retire: gap <-15.0pp | tracked 0/4 refreshes, wins 0/0, gap —pp, rec=keep-racing | bar not reached |
| vi-shadow:scorer-v2 | promote: >=4 refreshes tracked + cum gap >0 + Sharpe not worse + >=3/4 quarters; retire: gap <-15.0pp | tracked 0/4 refreshes, wins 0/0, gap —pp, rec=keep-racing | bar not reached |
| vi-shadow:scorer-v2-cap2 | promote: >=4 refreshes tracked + cum gap >0 + Sharpe not worse + >=3/4 quarters; retire: gap <-15.0pp | tracked 0/4 refreshes, wins 0/0, gap —pp, rec=keep-racing | bar not reached |
| vi-shadow:v1-top6 | promote: >=4 refreshes tracked + cum gap >0 + Sharpe not worse + >=3/4 quarters; retire: gap <-15.0pp | tracked 0/4 refreshes, wins 0/0, gap —pp, rec=keep-racing | bar not reached |
| vi-shadow:v3-nocheap | promote: >=4 refreshes tracked + cum gap >0 + Sharpe not worse + >=3/4 quarters; retire: gap <-15.0pp | tracked 0/4 refreshes, wins 0/0, gap —pp, rec=keep-racing | bar not reached |
| vi-shadow:v3-top6 | promote: >=4 refreshes tracked + cum gap >0 + Sharpe not worse + >=3/4 quarters; retire: gap <-15.0pp | tracked 0/4 refreshes, wins 0/0, gap —pp, rec=keep-racing | bar not reached |
| vi-us-book | none — mark-only shadow book; a future card decides US weight | weekly marks accumulating | n/a |

Strategy registry (`strategy-registry.json`): god-pit-liquidity-premium=dead(reject), liquidity-gated-momentum=retire(retire), mai-dual-momentum=incubate-paper, mean-reversion=dead, neglect-liquidity=retire(retire), sector-mom12=incubate-paper, stock-dualmom=dead, stock-mom6=dead, stock-trend=dead

## 5. Method & caveats

- read-only: no ledger mutation, no network, no re-marking — figures are as last written by the producer jobs
- evidence=forward rows are true OOS/live tracks; evidence=insample rows are selected-in-sample (optimism expected) — never mixed
- Sharpe shown only with >=20 observations (summary value preferred; eq-column fallback with inferred annualization)
- gold-eval strategy % is approximated (pnl-to-date / unit notional at window start); gold has no Sharpe (trade ledger, not equity curve)
- excess_pp = strategy ret% - benchmark ret% over the same ledger window; benchmarks differ per book (see bench_label)

### Job proposal (optional, not wired)

Weekly cadence fits the fastest-moving forward tracks (gold daily, set-eval daily, VI books weekly/quarterly). Candidate: `vi-scoreboard-weekly` on tony_dell after the 07:45 trading-shadow-alerts run — exec `python3 scripts/vi-scoreboard.py` + pathspec-commit `docs/reports/vi-scoreboard-*` (vi-paper-commit.sh twin). Needs a card + ssot.jobs.yml entry before install.

