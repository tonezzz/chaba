# VI strategy scoreboard — 2026-12-27

**17 of 27 forward-tracked variants ahead of their benchmark; oldest forward window = 52d; 1 still insufficient data**

> Mark-only, read-only rollup. In-sample figures carry optimism; forward figures are the honest read. Generated 2026-12-27T08:01:52+07:00 by `scripts/vi-scoreboard.py`.

## 1. Live variants — all tracked books

| book | variant | evidence | window | days | obs | ret % | bench % | excess pp | Sharpe | holdings/status | status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| vi-th | vi-th:book | forward | 2026-12-11 → 2026-12-13 | 2 | 2 | -0.15 | +0.00 | -0.15 | — | 6 positions: AEONTS.BK, BBL.BK, RCL.BK, SIRI.BK, SPALI.BK, T | accumulating |
| vi-th | vi-th:shadow:scorer-v1-cap2 | forward | — | — | — | +0.00 | -0.15 | +0.15 | — | 6 picks | accumulating |
| vi-th | vi-th:shadow:scorer-v2 | forward | — | — | — | +0.00 | -0.15 | +0.15 | — | 5 picks | accumulating |
| vi-th | vi-th:shadow:scorer-v2-cap2 | forward | — | — | — | +0.00 | -0.15 | +0.15 | — | 5 picks | accumulating |
| vi-th | vi-th:shadow:v1-exccre | forward | — | — | — | +0.00 | -0.15 | +0.15 | — | 3 picks | accumulating |
| vi-th | vi-th:shadow:v1-rank-q | forward | — | — | — | +0.00 | -0.15 | +0.15 | — | 16 picks | accumulating |
| vi-th | vi-th:shadow:v1-rank-top6 | forward | — | — | — | +0.00 | -0.15 | +0.15 | — | 6 picks | accumulating |
| vi-th | vi-th:shadow:v1-top6 | forward | — | — | — | +0.00 | -0.15 | +0.15 | — | 6 picks | accumulating |
| vi-th | vi-th:shadow:v3-nocheap | forward | — | — | — | +0.00 | -0.15 | +0.15 | — | 16 picks | accumulating |
| vi-th | vi-th:shadow:v3-top6 | forward | — | — | — | +0.00 | -0.15 | +0.15 | — | 6 picks | accumulating |
| vi-th | vi-th:shadow:vbt-rank | forward | — | — | — | +0.00 | -0.15 | +0.15 | — | 3 picks | accumulating |
| vi-us | vi-us:book | forward | 2026-12-14 → 2026-12-27 | 13 | 3 | +4.12 | +4.72 | -0.60 | — | 14 positions: CMCSA, INTU, QCOM, NKE, ACN, ADBE, CRM, MRK… | accumulating |
| set-eval | set-eval:oos | forward | 2026-12-14 → 2026-12-25 | 11 | 9 | +0.00 | +0.07 | -0.07 | — | FLAT | accumulating |
| set-eval | set-eval:oos-liq100m_lowvolq | forward | 2026-11-30 → 2026-12-25 | 25 | 17 | -0.52 | -0.81 | +0.29 | — | TISCO,SCB,BBL,ADVANC,OR,PTT,CPN,KTB,KBANK,BDMS,CPALL,EGCO,GU | accumulating |
| set-eval | set-eval:oos-liq10m_near52w | forward | 2026-11-30 → 2026-12-25 | 25 | 17 | +0.51 | -0.20 | +0.71 | — | CBG,BJC,ICHI,MAJOR,SJWD,TU,SCB,KBANK,BDMS,CRC,CHG,EGCO | accumulating |
| set-eval | set-eval:oos-liq50m_lowvolq | forward | 2026-11-30 → 2026-12-25 | 25 | 17 | -0.64 | -0.81 | +0.17 | — | TISCO,SPALI,SCB,BBL,ADVANC,OR,PTT,CPN,LH,KTB,KBANK,BDMS,CPAL | accumulating |
| set-eval | set-eval:oos-liqgate_mom6 | forward | 2026-12-14 → 2026-12-22 | 8 | 6 | +0.00 | +0.30 | -0.30 | — | 0 holdings (flat) | accumulating |
| set-eval | set-eval:oos-mtf-g0 | forward | 2026-12-14 → 2026-12-25 | 11 | 9 | +0.00 | +0.07 | -0.07 | — | FLAT | accumulating |
| set-eval | set-eval:oos-sma200entry | forward | 2026-12-21 → 2026-12-25 | 4 | 5 | +0.00 | -0.07 | +0.07 | — | FLAT | accumulating |
| set-eval | set-eval:oos_lowvolq | forward | 2026-11-30 → 2026-12-25 | 25 | 17 | +1.06 | -0.81 | +1.87 | — | TWZ,SCCC,KYE,SUC,SABINA,LALIN,MCS,LANNA,SNNP,KGI,VIBHA,TTW,T | accumulating |
| set-eval | set-eval:oos_mom6 | forward | 2026-12-14 → 2026-12-22 | 8 | 6 | +0.00 | +0.30 | -0.30 | — | 0 holdings (flat) | accumulating |
| set-eval | set-eval:oos_near52w | forward | 2026-11-30 → 2026-12-25 | 25 | 17 | +0.86 | -0.20 | +1.06 | — | BJC,CBG,MAJOR,ICHI,TKN,SJWD,PLAT,SAT,TU,SCB,KBANK,BDMS,CRC,C | accumulating |
| set-eval | set-eval:oos_ord100 | forward | 2026-12-21 → 2026-12-25 | 4 | 5 | +0.00 | — | — | — | FLAT | accumulating |
| set-eval | set-eval:sector-mom12-oos | forward | — | — | — | — | — | — | — | — | pending-seed |
| set-eval | set-eval:insample | insample | 2015-06-02 → 2026-12-25 | 4224 | 2814 | +75.09 | -67.92 | +143.01 | 0.62 | FLAT | insample-only |
| set-eval | set-eval:insample_dualmom | insample | 2016-01-04 → 2026-12-11 | 3994 | 2659 | -36.34 | +23.18 | -59.52 | -0.17 | KBANK,KCE,KKP,KTB,RATCH,TCAP,TISCO | insample-only |
| set-eval | set-eval:insample_mom6 | insample | 2016-01-04 → 2026-12-22 | 4005 | 2665 | +291.52 | +24.74 | +266.78 | 0.68 | AWC,BANPU,BJC,CBG,CRC,CRWD80,KCE,PANW80,VISA80,WUXIAT80 | insample-only |
| set-eval | set-eval:insample_ord100 | insample | 2015-06-02 → 2026-12-25 | 4224 | 2814 | +195.45 | — | — | 0.80 | FLAT | insample-only |
| set-eval | set-eval:insample_trend | insample | 2016-01-04 → 2026-12-11 | 3994 | 2659 | -19.06 | +23.18 | -42.24 | -0.03 | BANPU,BDMS,BEM,BH,COM7,CPALL,CRC,EGCO,GPSC,KBANK,KCE,KKP,KTB | insample-only |
| set-eval | set-eval:sector_global-overlay_mom12_regime6m_global | insample | 2007-01-31 → 2026-12-11 | 7254 | 239 | +206.88 | +119.56 | +87.32 | 0.53 | ETRON|PETRO|ENERG|BANK|TOURISM | insample-only |
| set-eval | set-eval:sector_sector-mom12_mom12_regime6m | insample | 2007-01-31 → 2026-12-11 | 7254 | 239 | +358.30 | +112.08 | +246.22 | 0.55 | ETRON|PETRO|ENERG|BANK|TOURISM | insample-only |
| gold-eval | gold-eval:oos | forward | 2026-11-02 → 2026-12-24 | 52 | 40 | -10.14 | -7.64 | -2.50 | — | LONG | accumulating |
| gold-eval | gold-eval:oos-hyst | forward | 2026-11-02 → 2026-12-07 | 35 | 26 | -7.57 | -4.31 | -3.26 | — | FLAT | accumulating |
| gold-eval | gold-eval:oos-mtf-verify | forward | 2026-11-02 → 2026-12-11 | 39 | 30 | -7.21 | -4.88 | -2.33 | — | LONG | accumulating |
| gold-eval | gold-eval:oos-sm2t15mh730 | forward | 2026-11-02 → 2026-12-24 | 52 | 40 | -8.44 | -7.64 | -0.80 | — | LONG | accumulating |
| gold-eval | gold-eval:oos-vol | forward | 2026-11-02 → 2026-12-24 | 52 | 40 | -2.45 | -7.64 | +5.19 | — | LONG | accumulating |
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
| vi-th:shadow:scorer-v1-cap2 | — | — | +0.00 | -0.15 | +0.15 | — | accumulating |
| vi-th:shadow:scorer-v2 | — | — | +0.00 | -0.15 | +0.15 | — | accumulating |
| vi-th:shadow:scorer-v2-cap2 | — | — | +0.00 | -0.15 | +0.15 | — | accumulating |
| vi-th:shadow:v1-exccre | — | — | +0.00 | -0.15 | +0.15 | — | accumulating |
| vi-th:shadow:v1-rank-q | — | — | +0.00 | -0.15 | +0.15 | — | accumulating |
| vi-th:shadow:v1-rank-top6 | — | — | +0.00 | -0.15 | +0.15 | — | accumulating |
| vi-th:shadow:v1-top6 | — | — | +0.00 | -0.15 | +0.15 | — | accumulating |
| vi-th:shadow:v3-nocheap | — | — | +0.00 | -0.15 | +0.15 | — | accumulating |
| vi-th:shadow:v3-top6 | — | — | +0.00 | -0.15 | +0.15 | — | accumulating |
| vi-th:shadow:vbt-rank | — | — | +0.00 | -0.15 | +0.15 | — | accumulating |
| vi-us:book | 2026-12-14 → 2026-12-27 | 13 | +4.12 | +4.72 | -0.60 | — | accumulating |
| set-eval:oos | 2026-12-14 → 2026-12-25 | 11 | +0.00 | +0.07 | -0.07 | — | accumulating |
| set-eval:oos-liq100m_lowvolq | 2026-11-30 → 2026-12-25 | 25 | -0.52 | -0.81 | +0.29 | — | accumulating |
| set-eval:oos-liq10m_near52w | 2026-11-30 → 2026-12-25 | 25 | +0.51 | -0.20 | +0.71 | — | accumulating |
| set-eval:oos-liq50m_lowvolq | 2026-11-30 → 2026-12-25 | 25 | -0.64 | -0.81 | +0.17 | — | accumulating |
| set-eval:oos-liqgate_mom6 | 2026-12-14 → 2026-12-22 | 8 | +0.00 | +0.30 | -0.30 | — | accumulating |
| set-eval:oos-mtf-g0 | 2026-12-14 → 2026-12-25 | 11 | +0.00 | +0.07 | -0.07 | — | accumulating |
| set-eval:oos-sma200entry | 2026-12-21 → 2026-12-25 | 4 | +0.00 | -0.07 | +0.07 | — | accumulating |
| set-eval:oos_lowvolq | 2026-11-30 → 2026-12-25 | 25 | +1.06 | -0.81 | +1.87 | — | accumulating |
| set-eval:oos_mom6 | 2026-12-14 → 2026-12-22 | 8 | +0.00 | +0.30 | -0.30 | — | accumulating |
| set-eval:oos_near52w | 2026-11-30 → 2026-12-25 | 25 | +0.86 | -0.20 | +1.06 | — | accumulating |
| set-eval:oos_ord100 | 2026-12-21 → 2026-12-25 | 4 | +0.00 | — | — | — | accumulating |
| gold-eval:oos | 2026-11-02 → 2026-12-24 | 52 | -10.14 | -7.64 | -2.50 | — | accumulating |
| gold-eval:oos-hyst | 2026-11-02 → 2026-12-07 | 35 | -7.57 | -4.31 | -3.26 | — | accumulating |
| gold-eval:oos-mtf-verify | 2026-11-02 → 2026-12-11 | 39 | -7.21 | -4.88 | -2.33 | — | accumulating |
| gold-eval:oos-sm2t15mh730 | 2026-11-02 → 2026-12-24 | 52 | -8.44 | -7.64 | -0.80 | — | accumulating |
| gold-eval:oos-vol | 2026-11-02 → 2026-12-24 | 52 | -2.45 | -7.64 | +5.19 | — | accumulating |
| set-eval:sector-mom12-oos | — | — | — | — | — | — | pending-seed |

### In-sample — selected-in-sample (optimism expected)

*rules were chosen on this window — read with discount*

| variant | window | days | ret % | bench % | excess pp | Sharpe | status |
|---|---|---|---|---|---|---|---|
| set-eval:insample | 2015-06-02 → 2026-12-25 | 4224 | +75.09 | -67.92 | +143.01 | 0.62 | insample-only |
| set-eval:insample_dualmom | 2016-01-04 → 2026-12-11 | 3994 | -36.34 | +23.18 | -59.52 | -0.17 | insample-only |
| set-eval:insample_mom6 | 2016-01-04 → 2026-12-22 | 4005 | +291.52 | +24.74 | +266.78 | 0.68 | insample-only |
| set-eval:insample_ord100 | 2015-06-02 → 2026-12-25 | 4224 | +195.45 | — | — | 0.80 | insample-only |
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
| vi-shadow:v1-exccre | promote: >=4 refreshes tracked + cum gap >0 + Sharpe not worse + >=3/4 quarters; retire: gap <-15.0pp | tracked 0/4 refreshes, wins 0/0, gap —pp, rec=keep-racing | bar not reached |
| vi-shadow:v1-rank-q | promote: >=4 refreshes tracked + cum gap >0 + Sharpe not worse + >=3/4 quarters; retire: gap <-15.0pp | tracked 0/4 refreshes, wins 0/0, gap —pp, rec=keep-racing | bar not reached |
| vi-shadow:v1-rank-top6 | promote: >=4 refreshes tracked + cum gap >0 + Sharpe not worse + >=3/4 quarters; retire: gap <-15.0pp | tracked 0/4 refreshes, wins 0/0, gap —pp, rec=keep-racing | bar not reached |
| vi-shadow:v1-top6 | promote: >=4 refreshes tracked + cum gap >0 + Sharpe not worse + >=3/4 quarters; retire: gap <-15.0pp | tracked 0/4 refreshes, wins 0/0, gap —pp, rec=keep-racing | bar not reached |
| vi-shadow:v3-nocheap | promote: >=4 refreshes tracked + cum gap >0 + Sharpe not worse + >=3/4 quarters; retire: gap <-15.0pp | tracked 0/4 refreshes, wins 0/0, gap —pp, rec=keep-racing | bar not reached |
| vi-shadow:v3-top6 | promote: >=4 refreshes tracked + cum gap >0 + Sharpe not worse + >=3/4 quarters; retire: gap <-15.0pp | tracked 0/4 refreshes, wins 0/0, gap —pp, rec=keep-racing | bar not reached |
| vi-shadow:vbt-rank | promote: >=4 refreshes tracked + cum gap >0 + Sharpe not worse + >=3/4 quarters; retire: gap <-15.0pp | tracked 0/4 refreshes, wins 0/0, gap —pp, rec=keep-racing | bar not reached |
| vi-us-book | none — mark-only shadow book; a future card decides US weight | weekly marks accumulating | n/a |

Strategy registry (`strategy-registry.json`): candlestick-pattern-reversals=reject(reject), chirp-matched-filter-suite=dead, donchian-overlay=incubate-paper, donchian-overlay-ext=reject, global-overnight-overlay=reject, god-pit-liquidity-premium=reject(recommend-reject), gold-champion-ladder=incubate-paper, gold-dip-conditioned-accumulate=candidate, limit-order-execution-overlay=candidate, liquidity-gated-momentum=retire(retire), mai-dual-momentum=incubate-paper, mai-dual-momentum-sma200-entry=candidate, mai-ord100-flat=candidate, mean-reversion=dead, meta-cadence-dual-mom=incubate-paper(incubate-marginal), meta-dd-breaker=dead(reject), meta-dual-momentum=incubate-paper(incubate-marginal), meta-regime-gate-flat=dead(reject), meta-regime-gate-gold=dead(reject), meta-regime-map-v1=candidate, meta-vol-target=incubate-paper(incubate-marginal), neglect-liquidity=retire(retire), sector-mom12=incubate-paper(incubate-marginal), sector-mom12-ls=candidate, session-intraday=candidate(reject), set-daily-gainer-ls=reject, set-jump-hazard=candidate, set-usd-pressure-regime-filter=candidate, stock-dualmom=dead, stock-mom6=dead(retire), stock-trend=dead, trend-donchian=candidate, trend-donchian-index=candidate, trend-pivot-trendline=candidate, trend-regression-channel=reject, vi-quality-value=incubate-paper(incubate)

## 5. Method & caveats

- read-only: no ledger mutation, no network, no re-marking — figures are as last written by the producer jobs
- evidence=forward rows are true OOS/live tracks; evidence=insample rows are selected-in-sample (optimism expected) — never mixed
- Sharpe shown only with >=20 observations (summary value preferred; eq-column fallback with inferred annualization)
- gold-eval strategy % is approximated (pnl-to-date / unit notional at window start); gold has no Sharpe (trade ledger, not equity curve)
- excess_pp = strategy ret% - benchmark ret% over the same ledger window; benchmarks differ per book (see bench_label)

### Scheduling

Wired 2026-12-15 as `vi-scoreboard-weekly` (docs/ssot/infrastructure/ssot.jobs.yml): Sunday 08:00 Asia/Bangkok on tony_dell — after vi-us-paper-refresh (Sun 06:30) and the daily 07:45 trading-shadow-alerts run. Exec `python3 scripts/vi-scoreboard.py` + vi-scoreboard-commit.sh pathspec-commit of docs/reports/vi-scoreboard-* (vi-paper-commit.sh twin). Runbook: docs/ssot/jobs/trading/2026-12-15-vi-scoreboard-weekly.yml.

