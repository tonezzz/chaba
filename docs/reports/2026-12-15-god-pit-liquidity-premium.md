# God candidate: PIT-native liquidity premium (all listed SET names)

- **Card:** `god-pit-native-liquidity-premium` (ref OPS-2451), Tony directive 2026-12-14 ("card them all, compute is cheap, elimination is quick")
- **Date:** 2026-12-15 · **Runner:** devin dispatch on tony-macbook, eval executed on tony-dell exec checkout (data is gitignored, lives there)
- **Scorer:** `experiments/trading-strategy-eval/score_god_pit_liq.py`
- **Artifacts:** `docs/reports/god-pit-liquidity-premium-2026-12-15/` (`pit-scorecard.json`, per-variant `ledger_*.csv`, `bench_ew_universe.csv`, `bench_median_universe.csv`, `pit-oracle-replay.json`, `pit-oracle-episodes.csv`, `basket-position-{lots,paths,episodes}-pit.csv`)

## Hypothesis

Bottom-turnover decile/quintile of **all listed names** earns a liquidity premium vs the universe. This is the honest resurrection of the retired `neglect-liquidity` idea: that strategy collapsed on true PIT (-22.9% vs +18.3% bench) because its edge was lookahead through *index membership* (it traded JTS/SAM/K KC while they were not SET100 members). This candidate removes the membership dimension entirely — the universe is every name with valid PIT price+turnover data (`set_pit_stocks`, 290 tickers), gated only by 45-day liveness. Current-constituent lookahead is impossible by construction.

## Contract (identical to `score_wave1_pit.py`)

- score = −trailing median daily turnover (THB, `close*volume`), 252d window, min 126 periods
- month-end close rebalance, equal weight, drift between rebalances, 0.15% × portfolio turnover cost
- window 2016-01-04 → 2026-12-14; delist convention = ffill freeze, held names drop at next rebalance
- benchmarks: `bench_ew` = daily equal-weight mean of live-universe returns (gross); `bench_median` = daily cross-sectional median (gross)

## Results

| variant | total ret | CAGR | Sharpe | maxDD | vs EW bench (+83.5%) |
|---|---|---|---|---|---|
| **decile** (bottom 10%, ~23 names) | **+756.7%** | 21.7% | 1.12 | −53.6% | +673pp |
| quintile (bottom 20%, ~46 names) | +307.6% | 13.7% | 0.89 | −53.3% | +224pp |
| bottom10 (fixed 10) | +259.1% | 12.4% | 0.60 | −55.4% | +176pp |
| decile + floor ≥1M THB/day | +59.7% | 4.4% | 0.30 | −59.6% | −24pp |
| decile + floor ≥5M THB/day | +640.8% | 20.1% | 0.34 | −56.1% | +557pp |
| decile + floor ≥10M THB/day | **−45.0%** | −5.3% | −0.22 | −72.3% | −129pp |
| decile + floor ≥50M THB/day | **−45.4%** | −5.4% | −0.18 | −72.3% | −129pp |

Benchmarks over the same window: EW all-universe **+83.5%** (Sharpe 0.40, maxDD −49.0%); **median stock −91.4%** (Sharpe −1.77) — the typical listed name is a slow ruin; the EW mean is carried by a few extreme winners.

### Subperiod stability (decile vs EW bench)

| window | strategy | bench | read |
|---|---|---|---|
| 2016–2018 | +17.2% | +48.1% | **underperforms** |
| 2019–2021 | +180.4% | +53.3% | big win |
| 2022–2024 | −6.8% | −27.7% | flat, less bad |
| 2025–end | +173.9% | +10.9% | big win |

### Liquidity-floor / executable-size sensitivity

Median turnover of picked names: **0.3M THB/day** (decile), 0.8M (quintile), 0.2M (bottom10) — roughly $9k USD/day. The premium is concentrated in names too small to trade at any real size. At a 10M THB/day floor the decile variant loses −45%; at 50M it also loses −45% (only ~94 eligible names remain, picks shift to a different, losing cohort). The 5M-floor +640% figure is a small-sample artifact: +713.6% of it came from 2016–2018 alone.

### Basket-Oracle capture (decile, 110 episodes / quintile, 147)

- decile: actual median +6.0%/episode; hindsight capture median 15.5%, constrained capture median 86.8% (the monthly timing captures most of what was achievable inside the holding window)
- top hindsight regrets are multi-bagger lottery names: JTS +716% actual (oracle +2482%), SAM, GJS, KKC (−98% actual vs +570% oracle), TSTH — i.e. the equity-curve alpha is a handful of micro-cap multi-baggers, not a broad premium

## Verdict: **REJECT** (do not incubate)

The hypothesis as literally stated — "bottom-turnover names earn a premium vs universe median" — is *confirmed* (+756% vs −91% median, +83% EW). But it fails the program's execution-realism gate:

1. **Capacity**: picks trade ~0.3M THB/day; the edge dies at ≥10M THB/day floors (−45%). This is a micro-cap lottery, not a harvestable liquidity premium.
2. **Concentration**: median stock outcome is −91%; alpha is carried by a few multi-baggers (JTS/SAM/GJS) inside two subperiods (2019–21, 2025+); 2016–18 the strategy *lost* to bench.
3. **Same mechanism as the retired card, different door**: `neglect-liquidity` died because non-member winners carried it; this variant confirms the effect is real but lives precisely in the untradeable tail — the premium and the implementability are mutually exclusive here.

Recommendation recorded on the card: **reject**; keep artifacts + scorer for provenance. If Tony wants a follow-up, the honest version is a capacity-bounded variant (e.g. floor ~2–5M THB/day with sector/size controls) — but the floor sweep already shows the premium is not monotone in tradability, so expectations should be low.

## Reproduce

```bash
# on tony-dell exec checkout (data is gitignored, only exists there):
cd ~/CascadeProjects/chaba/experiments/trading-strategy-eval
/usr/bin/python3 score_god_pit_liq.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out <out-dir>
```

Note: `~/CascadeProjects/chaba/venv` currently lacks numpy — use system `/usr/bin/python3` (numpy 2.3.5 / pandas 2.3.3 present).
