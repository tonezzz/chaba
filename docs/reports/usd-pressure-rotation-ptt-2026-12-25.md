# SET USD-pressure rotation — PTT-centered exploratory screen

**Date:** 2026-12-25 · **Card:** set-usd-pressure-rotation-explore (OPS-3354)
**Register id:** `set-usd-pressure-rotation`
**Harness run:** `experiments/gold-thb-usd-causality/screens/runs/set-usd-pressure-rotation-ptt-20261225T121554Z.json`

## TL;DR — verdict: REGIME CONFIRMATION, NOT A PTT-SPECIFIC EDGE

The first PTT-centered exploration **does support the broad USD-pressure
regime**: when 21d USD/THB and 21d DXY rise together, forward 21d absolute
returns are materially worse for PTT, PTTGC, IVL, and the DELTA reference.
It **does not yet support a stock-specific PTT edge**: PTT's excess return
vs SET weakens and does not split-replicate, while excess vs the petro
basket is essentially zero. The clean read is **market/sector beta plus
within-SET defensive rotation**, not a standalone PTT timing signal.

Practical interpretation:

- use USD-pressure as **risk context / exposure diagnostics**;
- do **not** use it yet as an automatic sell rule;
- gold-rotation remains unsupported as a stock-selection or market-timing
  signal.

## Pre-registered design for this exploration

Primary/comparison/control design from the card:

- **Primary:** PTT
- **Comparison:** PTTGC, IVL
- **Sensitivity:** PTTEP
- **Controls:** BDMS, CPALL
- **Reference:** DELTA (the source hypothesis; not a new independent test)

Regimes:

```text
usd_pressure   = 21d USD/THB change > 0 AND lagged 21d DXY change > 0
gold_rotation  = lagged 21d gold change > 0 AND 21d SET change < 0
foreign_sell   = publication-lagged monthly foreign-flow fz12 < -1.5
usd_x_foreign  = usd_pressure AND foreign_sell
```

Outcomes: forward 21d/63d simple returns, measured as:

- `abs`: stock absolute return
- `exset`: stock minus SET
- `expetro`: stock minus equal-weight PTT/PTTGC/PTTEP/IVL basket

US/global macro series are lagged one trading day before alignment to Thai
decision dates. Monthly foreign-flow month `t` becomes active only in month
`t+2`, matching the publication-lag convention used by the foreign-flow
study. The primary statistics are **non-overlapping forward windows**;
overlapping cells are diagnostic only.

Data window: approximately 2016-12-26 through 2026-12-25 for stocks and
USD/THB; DXY/gold/Brent through 2026-12-24 because of the one-day macro
lag. Thai stocks are Yahoo adjusted daily bars; SET is the lab archive
extended with the current-year siamchart archive. This is an exploratory
single-name screen, not a full PIT universe backtest.

## Primary result — USD-pressure, forward 21d absolute returns

`diff` is mean return in-regime minus mean return out-of-regime.
Negative is adverse, as the rumor predicts.

| asset | n nonoverlap | mean in | mean out | diff | approx t | split replicates |
|---|---:|---:|---:|---:|---:|---|
| PTT | 39 | -1.32% | +1.53% | **-2.85pp** | **-2.71** | yes |
| PTTGC | 39 | -2.07% | +1.63% | **-3.70pp** | -1.79 | yes |
| IVL | 39 | -1.81% | +1.58% | **-3.39pp** | -1.74 | yes |
| PTTEP | 39 | +0.21% | +1.56% | -1.35pp | -0.85 | no |
| BDMS | 39 | +0.60% | +0.17% | +0.43pp | +0.43 | no |
| CPALL | 39 | +0.18% | +0.20% | -0.02pp | -0.02 | no |
| DELTA reference | 39 | -0.57% | +7.76% | **-8.34pp** | **-2.02** | yes |

This is the strongest support for the rumor's macro-regime component.
PTT is not an isolated artifact: the same directional adverse effect
appears in the petrochemical/exporter comparison names and in DELTA.

## But the effect is mostly market/sector beta, not PTT-specific alpha

Forward 21d excess returns vs SET under USD-pressure:

| asset | diff vs SET | approx t | split replicates |
|---|---:|---:|---|
| PTT | -1.13pp | -1.40 | no |
| PTTGC | -1.98pp | -1.14 | no |
| IVL | -1.67pp | -1.04 | yes |
| PTTEP | +0.36pp | +0.25 | no |
| BDMS | +2.15pp | +2.14 | no |
| CPALL | +1.70pp | +1.70 | no |
| DELTA reference | -6.62pp | -1.74 | yes |

For PTT specifically, excess vs the petro basket is **zero**:

```text
PTT h21 excess-vs-petro diff = -0.03pp, t=-0.03
```

The controls are informative: BDMS and CPALL show positive relative
performance during the same regime. That is consistent with **defensive
rotation inside the SET** when the dollar/baht regime tightens, not with a
petrochemical-specific alpha signal. IVL and DELTA have stronger relative
weakness; PTT sits closer to broad-market/sector exposure.

## 63d horizon

The h63 absolute cells are directionally negative for PTT, PTTGC, IVL,
PTTEP, BDMS, and CPALL, but n falls to 15 non-overlapping episodes and the
t-stats are weak. Treat h63 as low-power context, not confirmation.

## Gold-rotation and foreign-sell cells

Forward 21d absolute returns under `gold_rotation`:

| asset | diff | approx t |
|---|---:|---:|
| PTT | -0.83pp | -0.68 |
| PTTGC | -0.54pp | -0.26 |
| IVL | -2.12pp | -0.92 |
| PTTEP | -1.83pp | -0.92 |
| BDMS | -1.02pp | -0.79 |
| CPALL | +0.20pp | +0.15 |
| DELTA reference | +3.22pp | +0.62 |

No gold-rotation cell clears the screen. This extends the earlier DELTA
result: the data still does **not** validate “money leaves Thai equities
for gold” as a usable standalone signal.

Foreign-sell is underpowered in this design. PTT h21 is positive
(+4.53pp, t=+1.74) but only **n=8** publication-lagged episodes and no
split replication. Do not interpret this as evidence that foreign selling
is bullish; it is mostly a warning that the monthly-flow state is too
coarse for single-name 21d inference. The combined `usd_x_foreign` cell
has too few active episodes to score.

## Oil-state diagnostics

Oil is an obvious confound for PTT, so the script scored simple Brent
states as diagnostics rather than claiming a full multivariate control:

| state | n true/false | PTT h21 diff | approx t |
|---|---:|---:|---:|
| Brent 21d up | 22/41 | -2.22pp | -1.50 |
| Brent 21d down | 22/30 | -3.62pp | -1.84 |

Both oil-up and oil-down states are associated with weaker PTT forward
returns in this sample. That does not isolate oil causality; it warns that
oil, dollar, global risk appetite, and sector beta are entangled. A proper
next pass should use residualized or regression-controlled returns rather
than more univariate bins.

## Catalog placement

Registered as idea `set-usd-pressure-rotation` in
`docs/ssot/idea-register.yml`, as screens-harness config
`experiments/gold-thb-usd-causality/screens/hypotheses/set-usd-pressure-rotation-ptt.yml`,
and as strategy-registry feature candidate
`set-usd-pressure-regime-filter`.

No event-taxonomy row was added: USD-pressure is a continuous,
endogenous market regime rather than a dated exogenous event class.
If a later study defines clustered regime-onset episodes, the correct
taxonomy addition would be a new `fx_usd_pressure_onset` class rather
than overloading `fx_intervention` or `gold_politics`.

## Multiple-testing and data caveats

- The harness emits **105 cells** across assets × regimes × horizons ×
  outcomes. Seven cells clear the cheap screen, but the screen sign-convention
  and split replication are **not** a full FDR/placebo procedure.
- Non-overlapping h21 gives only **39 observations**; h63 gives 15.
- Single-name data are Yahoo adjusted bars, not the lab's split-audited
  siamchart member panel. This is acceptable for exploration but should be
  upgraded before promotion.
- The test uses current liquid large caps; no delisting/universe claim is
  made.
- Yahoo rows are fetched live at run time, so exact values can drift if
  Yahoo revises recent bars.
- The result is conditional-return evidence, not a costed trading system.

## Research verdict

| question | current answer |
|---|---|
| Is joint USD/THB + DXY strength adverse for Thai large caps? | **Yes, exploratory support** |
| Is PTT specifically impaired beyond market/sector beta? | **No / not yet demonstrated** |
| Is there a petrochemical-basket-wide adverse regime? | **Yes, directionally** |
| Is gold rotation a validated destination/signal? | **No** |
| Is this ready for a trading rule? | **No** |
| Is it worth keeping as a regime feature? | **Yes — MONITOR / feature candidate** |

Recommended next step: pre-register a stricter validation using the lab's
split-adjusted siamchart data, residualized returns, and circular-shift or
block-bootstrap placebos. The target hypothesis should be framed as a
**regime feature** — e.g. whether USD-pressure adds incremental explanatory
power to market/sector momentum — not as a standalone PTT sell signal.

## Reproduce

```bash
cd experiments/gold-thb-usd-causality
python3 screens/run_screen.py \
  screens/hypotheses/set-usd-pressure-rotation-ptt.yml \
  --data /path/to/gold-thb-usd-causality/data
```

Research script:

```bash
.venv/bin/python research/usd_pressure_rotation.py \
  --data /path/to/gold-thb-usd-causality/data \
  --output /tmp/usd_pressure_rotation.json
```

The harness run also required a small `plugins.py` fix so subprocess
`output` placeholders (`{tmp}`/`{data}`) are expanded before parser input.
