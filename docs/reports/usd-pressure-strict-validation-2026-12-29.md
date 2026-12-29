# SET USD-pressure strict validation — rotation, risk, mechanism, timing

**Date:** 2026-12-29 · **Card:** set-usd-pressure-strict-validation (OPS-3365)
**Register id:** `set-usd-pressure-rotation`
**Harness run:** `experiments/gold-thb-usd-causality/screens/runs/set-usd-pressure-strict-validation-20261229T145941Z.json`
**Research script:** `experiments/gold-thb-usd-causality/research/usd_pressure_strict.py`

## TL;DR — verdict: BROAD REGIME SURVIVES; ROTATION/RISK/MECHANISM REMAIN UNPROVEN

Using the longer canonical siamchart + macro CSV sample, the broad **SET absolute-return effect survives the strict h21 screen**: forward 21d returns are -1.46pp worse inside joint USD/THB+DXY pressure, with circular-shift placebo p=0.014, BH q=0.065, split replication, and adverse sign in 100% of non-overlap phase offsets. That is real conditional-regime evidence.

But the economically useful versions are weaker:

- **Cyclical baskets are directionally weaker but not strict-validated** (h21 diff -1.13pp, q=0.156).
- **Defensive-cyclical rotation is sign-consistent but small/noisy** (+0.57pp, positive in 100% of h21 phases, q=0.290).
- **Tail-risk evidence is mixed** (tail-loss frequency +9.61pp, q=0.156; volatility is flat and drawdown is insignificant).
- **Gold-THB remains unsupported** (phase-median effect approximately zero/negative; positive in only 48% of phases).
- **Control regressions attenuate the dummy effect**, so incremental explanatory power after SET trend/oil/rates/gold controls is not established.
- **Frozen walk-forward checks do not validate the binary feature as a stand-alone forecaster**; out-of-sample MSE improvement is small, phase-sensitive, and inconsistent across outcomes.

Single-name sensitivities are directionally coherent — especially DELTA — but they are informational only. This batch was explicitly **not** designed to cherry-pick another stock-specific edge.

## Data and validation upgrades versus the first pass

This run upgrades the first Yahoo/single-name exploration in five ways:

1. **Siamchart SET panel** from the canonical FDI data tier, with member-day split artifacts masked at `|daily log return| > 0.4`.
2. **Canonical local macro CSVs** for USD/THB, gold, DXY, Brent, and US10Y where available, instead of live Yahoo-only series.
3. **Basket/cross-section tests** using the existing sector map plus pre-declared cyclical/defensive/custom baskets.
4. **Risk outcomes**: forward volatility, maximum drawdown, worst 5d move, and tail-loss probability.
5. **Validation controls**: circular-shift placebos (`B=500`), BH-FDR q-values, first/second split replication, era replication, all-phase non-overlap robustness, mechanism interactions, and simple control regressions.

Primary sample: 2014-12-11 through 2026-12-28, 2,927 Thai trading rows. Macro series are lagged one trading day before Thai-close alignment. Foreign-flow month `t` becomes active in month `t+2`. Raw siamchart closes are not dividend/corporate-action adjusted; the split mask removes large artifacts but this is not a full total-return panel. Forward “returns” below are summed log returns; at these magnitudes log-point differences are close to simple percentage-point differences, but they are not exact simple-return percentages. Baskets use current sector-map membership, so early-period cross-sections carry membership/survivorship caveats.

Important reproducibility note: the first strict intermediate run accidentally inherited Yahoo's roughly 10y macro window, effectively starting in 2017. Switching to canonical CSVs extended the sample back to late 2014 and materially weakened some single-name/petrochemical point estimates. The full canonical sample is the primary evidence here; era sensitivity is reported explicitly rather than hidden.

## 1. Key h21 tests — mean forward returns inside vs outside USD-pressure

`diff` is in-regime minus out-of-regime. Negative is adverse for absolute returns. `phase+` is the share of all 21 possible non-overlapping phase offsets whose effect is in the hypothesized direction. BH q-values are computed only over the 14 confirmatory regime/rotation/gold/risk cells; single-name and defensive-absolute rows are sensitivity diagnostics marked `info`.

| test | mean in | mean out | diff | t | placebo p | BH q | phase+ | split rep. |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| SET absolute | -0.93% | +0.52% | **-1.46pp** | -1.89 | **0.014** | **0.065** | **100%** | yes |
| cyclical absolute | -0.52% | +0.61% | -1.13pp | -1.05 | 0.104 | 0.156 | **100%** | yes |
| defensive absolute (info) | -0.30% | +0.26% | -0.56pp | -0.79 | 0.848 | info | 5% | no |
| defensive-cyclical spread | +0.22% | -0.35% | **+0.57pp** | +0.64 | 0.228 | 0.290 | **100%** | yes |
| PTT absolute (info) | -1.01% | +0.84% | -1.86pp | -1.34 | 0.080 | info | **100%** | yes |
| PTTGC absolute (info) | -1.17% | +0.34% | -1.50pp | -0.75 | 0.128 | info | 95% | yes |
| IVL absolute (info) | -0.80% | +0.64% | -1.45pp | -0.75 | 0.196 | info | 95% | yes |
| DELTA absolute (info) | -1.88% | +4.85% | **-6.73pp** | **-2.34** | 0.010 | info | **100%** | yes |
| gold-THB absolute | +1.36% | +0.47% | +0.89pp | +1.24 | 0.080 | 0.156 | **48%** | no |
| SET forward vol | 13.09% | 13.21% | -0.13pp | -0.10 | 0.531 | 0.555 | 76%* | no |
| SET max drawdown | -4.35% | -3.74% | -0.61pp | -1.13 | 0.108 | 0.156 | 100% | yes |
| SET tail-loss prob. | 16.67% | 7.06% | **+9.61pp** | +1.65 | 0.058 | 0.156 | 86%* | yes |

\* For risk tests `phase+` means the hypothesized risk-increasing direction; sign consistency is supportive only when the magnitude and FDR evidence are also present.

**Strict survivor count: 1/47 cells — `key/set_abs_h21`.** The confirmatory grid is intentionally limited to regime/rotation/gold/risk questions. Single-name rows and overlapping basket-scan rows are informational and cannot count as survivors.

Interpretation: the robust object is the **broad SET conditional regime**, not a stock-specific or sector-specific alpha. Cyclical and rotation hypotheses point the same way but do not independently clear the strict gate.


## 2. PTT excess returns and frozen walk-forward check

The strict batch adds explicit PTT excess-return outcomes to test whether the first-pass PTT result was stock-specific rather than broad beta. It was not:

| outcome | h21 diff | t | placebo p | split replication |
|---|---:|---:|---:|---|
| PTT excess vs SET | -0.42pp | -0.43 | 0.329 | no |
| PTT excess vs petrochemical basket | -0.62pp | -0.76 | 0.208 | directionally yes, weak |

The h63 excess cells flip positive and remain phase/era unstable. Together with the basket evidence, this reinforces the earlier conclusion: **USD-pressure is a broad market/sector regime, not a validated PTT-specific edge.**

I also ran a simple frozen expanding-window walk-forward check on non-overlapping h21 observations. Positive values mean lower out-of-sample MSE when adding the frozen binary `usd_pressure` feature. The table reports the median across all 21 phase offsets and the share of phases with positive improvement:

| outcome | signal vs mean-only | positive phases | incremental vs controls | positive phases |
|---|---:|---:|---:|---:|
| SET | -0.19% MSE | 48% | -0.03% MSE | 48% |
| cyclical basket | +0.11% MSE | 52% | -0.34% MSE | 48% |
| defensive-cyclical spread | -0.31% MSE | 38% | +0.05% MSE | 57% |
| PTT | -2.16% MSE | 43% | +2.12% MSE | 81% |

No outcome shows consistent improvement in both comparisons. PTT's positive median incremental value is contradicted by a negative phase-0 incremental value and by the insignificant excess-return evidence; spread incremental improvement is also tiny and phase-0 negative. This is not a costed trading-book test, but it is another reason not to promote the binary feature as a stand-alone predictor.

## 3. Rotation cross-section — where the pressure lands

Forward h21 absolute-return diff under USD-pressure, informational overlapping baskets:

| basket | diff | t | placebo p | scan BH q | split rep. |
|---|---:|---:|---:|---:|---|
| electronics | **-3.04pp** | -1.66 | 0.062 | 0.606 | yes |
| fitout | **-3.04pp** | -1.66 | 0.049 | 0.606 | yes |
| exporter_industrial | -2.26pp | -1.31 | 0.074 | 0.606 | yes |
| telecom | -2.16pp | -1.99 | 0.012 | 0.606 | yes |
| utilities | -1.30pp | -0.90 | 0.062 | 0.606 | yes |
| petrochem | -1.27pp | -0.86 | 0.185 | 0.606 | yes |
| power | -1.16pp | -1.01 | 0.160 | 0.606 | no |
| cyclical_core | -1.13pp | -1.05 | 0.123 | 0.606 | yes |
| healthcare | -0.94pp | -1.14 | 0.148 | 0.606 | yes |
| operations | -0.85pp | -0.94 | 0.086 | 0.606 | yes |
| defensive_broad | -0.69pp | -0.89 | 0.160 | 0.606 | no |
| construction | -0.63pp | -0.76 | 0.284 | 0.606 | yes |
| suppliers | -0.59pp | -0.39 | 0.284 | 0.777 | yes |
| defensive_core | -0.56pp | -0.79 | 0.222 | 0.606 | yes |
| banks | -0.49pp | -0.49 | 0.383 | 0.739 | yes |
| logistics | -0.47pp | -0.59 | 0.259 | 0.702 | yes |
| estates | +0.04pp | +0.04 | 0.543 | 0.966 | no |
| tourism | +0.08pp | +0.06 | 0.506 | 0.966 | no |
| autos | +2.22pp | +0.93 | 0.852 | 0.606 | no |

The cross-section is economically coherent: electronics/exporter/petrochemical/cyclical groups are more negative, while healthcare/defensive groups are less negative. But the magnitudes are small, the baskets overlap, and scan q-values are weak. Treat this as mechanism support for rotation, not as proof of a basket long/short edge.

## 4. Mechanism decomposition — joint state matters more than either leg alone

Descriptive overlapping h21 means by macro state:

| state | days | SET | cyclical | defensive | def-cyc spread | gold-THB |
|---|---:|---:|---:|---:|---:|---:|
| both legs up = USD-pressure | 1,084 | **-0.90%** | **-0.91%** | -0.36% | **+0.54pp** | +0.83% |
| USD/THB up only | 302 | +0.33% | **+1.16%** | -0.16% | -1.32pp | +1.26% |
| DXY up only | 492 | +0.00% | -0.05% | -0.08% | -0.03pp | +0.14% |
| neither | 1,049 | +0.74% | +1.13% | +0.56% | -0.57pp | +1.03% |

Interpretation: the adverse state is not simply “baht weak” or “dollar strong” in isolation. **USD/THB-only is not adverse for cyclicals; the joint state is.** This supports the original joint-regime construction as a descriptive state variable, although it does not prove causality.

Control regressions on non-overlapping h21 observations, controlling for trailing SET trend, Brent, US10Y change, and gold move:

| outcome | usd_pressure dummy coef | t | continuous USD/THB t | continuous DXY t | model R² |
|---|---:|---:|---:|---:|---:|
| SET | -0.97pp | -1.17 | -0.33 | -0.51 | 0.062 |
| cyclical | -0.86pp | -0.75 | -0.24 | -0.59 | 0.039 |
| defensive | -0.04pp | -0.05 | -0.14 | -0.71 | 0.030 |
| def-cyc spread | +0.82pp | +0.84 | +0.16 | +0.13 | 0.029 |
| PTT | -0.81pp | -0.56 | -0.75 | +0.28 | 0.056 |

The dummy remains directionally negative but attenuates and loses significance after simple controls. Neither continuous leg is independently decisive. Two readings are possible:

1. the signal is a nonlinear joint state rather than a linear USD/THB/DXY beta; or
2. part of the raw conditional effect is just proxying for trailing market/oil/rates/gold conditions.

Current evidence cannot distinguish those strongly enough for promotion. This is the main reason the broad screen survivor should remain a **feature candidate**, not a trading rule.

## 5. SET-trend and foreign-flow interactions

| state | days | SET | cyclical | defensive | def-cyc spread |
|---|---:|---:|---:|---:|---:|
| USD-pressure + SET 63d up | 478 | -0.48% | -0.10% | -0.56% | -0.47pp |
| USD-pressure + SET 63d down | 606 | **-1.24%** | **-1.57%** | -0.20% | **+1.37pp** |
| USD-pressure + extreme foreign-sell | 45 | +0.75% | +1.59% | +0.87% | -0.72pp |
| USD-pressure, no extreme foreign-sell | 1,039 | -0.97% | -1.02% | -0.42% | +0.60pp |
| no USD-pressure + extreme foreign-sell | 154 | +0.04% | +0.43% | -0.87% | -1.31pp |

The adverse effect is worse when the SET is already in a downtrend. That makes USD-pressure look more like a **confirmation/amplifier regime** than a standalone crash trigger.

The foreign-flow interaction is low-n and counterintuitive: when extreme publication-lagged foreign selling overlaps USD-pressure, forward returns are positive. Do not read this as bullish flow evidence. More likely, the coarse monthly lag identifies capitulation after much of the move has happened. Daily flow data is still required.

## 6. Onset/persistence/exit shape

Descriptive overlapping h21 means by position inside/outside the regime:

| timing bucket | days | SET | cyclical | defensive | def-cyc spread |
|---|---:|---:|---:|---:|---:|
| onset days 1–5 | 369 | +0.33% | +0.61% | +0.39% | -0.22pp |
| persistent days 6–21 | 497 | **-1.42%** | **-1.71%** | -0.58% | **+1.13pp** |
| persistent day 22+ | 218 | **-1.84%** | -1.72% | -1.18% | +0.53pp |
| first 10 days after exit | 608 | +0.39% | +0.91% | +0.17% | -0.73pp |
| other outside days | 1,235 | +0.52% | +0.78% | +0.32% | -0.46pp |

The negative forward-return effect is concentrated in **persistent** regime days, not the first onset print. Exits are followed by relatively better forward returns. This is economically plausible but still descriptive: the buckets overlap, are not episode-weighted, and are not yet a tradable onset/exit rule.

## 7. h63 horizon — strong base-phase estimates, weak phase robustness

At h63 the base non-overlap phase looks strong:

- SET h63: **-4.97pp**, t=-2.57, placebo p=0.002, q=0.014.
- cyclical h63: **-7.67pp**, t=-2.93, placebo p=0.002, q=0.014.
- defensive-cyclical spread h63: **+4.14pp**, t=+1.41, q=0.119.

But these cells fail the all-phase robustness gate: only about **57%** of the 63 possible phase offsets have positive directional effect, and median signed t-values are only +0.30 to +0.35. In other words, the strong h63 result depends heavily on where the non-overlapping windows start. Treat h63 as suggestive, not validated.

## 8. Era replication — broad SET effect is recurrent; rotation is not stable

Non-overlapping h21 diff / approximate t / n_true:

| test | pre-2021 | 2021–2023 | 2024+ |
|---|---:|---:|---:|
| SET absolute | -0.74pp/-0.6/n25 | **-2.35pp/-2.0/n15** | -1.97pp/-1.4/n14 |
| cyclical absolute | -1.16pp/-0.7/n25 | -1.15pp/-0.7/n15 | -0.97pp/-0.4/n14 |
| def-cyc spread | +0.89pp/+0.7/n25 | **-0.59pp/-0.4/n15** | +0.95pp/+0.4/n14 |
| PTT absolute (info) | -1.96pp/-0.7/n24 | **-3.10pp/-2.0/n15** | -0.23pp/-0.2/n14 |
| PTTGC absolute (info) | -2.39pp/-0.8/n25 | **+1.65pp/+0.7/n15** | -2.60pp/-0.5/n14 |
| DELTA absolute (info) | -3.46pp/-1.0/n25 | -2.72pp/-0.4/n15 | **-16.87pp/-2.7/n14** |
| gold-THB absolute | **+1.89pp/+1.9/n25** | +0.05pp/+0.0/n15 | -0.37pp/-0.2/n14 |
| SET tail-loss prob. | +9.48pp/+1.1/n25 | +13.33pp/+1.5/n15 | +6.43pp/+0.5/n14 |

This is more favorable for the broad regime than the first short-sample read: SET absolute is negative in all three eras. But the rotation spread flips sign in 2021–2023, PTTGC is unstable, and gold-THB's positive effect is mostly pre-2021. The macro mechanism is therefore not time-invariant at the stock/rotation level.

## 9. Answers to the four pre-registered questions

| question | answer |
|---|---|
| 1. Do defensives outperform cyclicals during USD-pressure? | **Directionally yes, but not validated.** Spread +0.57pp h21, positive in all phase offsets and split-replicating, yet t=0.64/q=0.290 and era-unstable. |
| 2. Does USD-pressure predict forward volatility/drawdown/tail risk? | **Mixed, not proven.** Tail-loss frequency rises +9.61pp and max drawdown is directionally worse, but q=0.156 and volatility is flat. |
| 3. Is the mechanism USD/THB-only, DXY-only, oil/rates/SET trend, or gold? | **Descriptively a joint nonlinear state.** USD/THB-only is not adverse; joint state is. But controls attenuate the dummy, so incremental explanatory power is unproven. Gold-THB leg unsupported. |
| 4. Are onset/exit more informative than the binary state? | **Descriptively yes, not yet validated.** Adverse returns concentrate in persistent days 6+; onset and post-exit windows look better. Needs an episode-weighted test. |

## Research verdict

| claim | verdict |
|---|---|
| Joint USD/THB + DXY strength is an adverse h21 regime for the broad SET | **Supported at strict-screen level** |
| The effect is incremental after simple macro/SET-trend controls | **Not established** |
| Cyclicals are hit harder than defensives | **Directionally supported, not strict-validated** |
| Defensive rotation inside SET is a usable standalone edge | **Not yet** |
| USD-pressure predicts tail risk | **Mixed / monitor** |
| Gold-THB is a reliable rotation destination | **Not supported** |
| The effect is stable across all eras and horizons | **No — h63 phase-sensitive; rotation era-unstable** |
| Ready for a standalone trading rule | **No** |
| Useful as a regime feature / risk overlay input | **Yes, candidate remains justified** |

## Recommended next step

Do not cherry-pick more single stocks. The next pre-registered batch should be a **portfolio/episode validation**:

1. build a frozen cyclical-minus-defensive or defensive-minus-cyclical basket rule;
2. episode-weight regime onset/persistence/exit rather than overlapping daily rows;
3. test net-of-cost long/short and overlay implementations;
4. test interaction with SET trend as an explicit feature rather than a post-hoc bin;
5. use daily foreign-flow data once enough forward observations accrue;
6. require frozen walk-forward/out-of-sample improvement in an actual paper book before any promotion.

## Reproduce

```bash
cd experiments/gold-thb-usd-causality
.venv/bin/python screens/run_screen.py \
  screens/hypotheses/set-usd-pressure-strict-validation.yml
```

Direct research script:

```bash
.venv/bin/python research/usd_pressure_strict.py \
  --out /tmp/usd_pressure_strict.json --boot 500
```

The script resolves the shared data tier in this order: explicit args, `DATA_DIR`, `~/CascadeProjects/chaba-data/...`, canonical checkout fallback, then local lab `data/`.
