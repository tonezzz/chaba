# Corporate-action dataset + total-return variant + series-break detector

Card: `trading-corporate-action-total-return` (from
`data-quality-execution-realism.md` §4.2–4.3). Date: 2026-12-15.
Worktree: `dispatch-wt-20261215-154030-from-card-trading-data-quality`.

## What was built

| Deliverable | Where |
|---|---|
| Canonical CA/dividend dataset (v1, committed) | `experiments/trading-strategy-eval/corporate-actions-v1.jsonl` — 7,529 normalized events, 244/290 universe symbols |
| Dataset builder (SET API + Yahoo merge) | `experiments/trading-strategy-eval/build_corporate_action_dataset.py` |
| Yahoo events harvester | `experiments/gold-thb-usd-causality/live/fetch_yahoo_events.py` |
| SET CA harvester (any ticker list, Incapsula path) | `experiments/gold-thb-usd-causality/live/fetch_set_corporate_actions.py` |
| Total-return panel builder | `experiments/trading-strategy-eval/build_total_return.py` → `<panel>_tr/` dirs on tony-dell data dir (gitignored, regenerated) |
| Series-break detector | `experiments/trading-strategy-eval/detect_series_breaks.py` → `series-breaks.json` (committed here) |
| Scorer TR/breaks flag | `score_wave1.py --price-mode total-return --series-breaks <json>`; same flags on `score_wave1_pit.py` |
| Sensitivity driver | `experiments/trading-strategy-eval/tr_sensitivity.py` → `tr-sensitivity.json` |

## Data sources and coverage

- **SET factsheet API** (`stock_corpaction` + `stock_divhist` XD):
  authoritative but shallow (~2021+). Harvested for the full PIT
  universe this session — 239 non-SET50 tickers via the
  `fetch_set_bulk.py` warmed-page Incapsula path
  (`fetch_set_corporate_actions.py`), on top of the 52 SET50 names
  already cached. Result: 291 ticker dirs, 244 with corpaction data,
  32 endpoint 404s (delisted/renamed: TFD, THCOM, TMB, U, ZMICO, …).
- **Yahoo `events=div,splits`**: deep history (~listing) for cash
  dividends and share multipliers; Thai stock dividends arrive AS
  splits (COM7 2022-03-11 "2:1" == SET XD(ST) "1:1"). 230/290 symbols
  harvested; 60 persistent 404s (BIGC, DTAC, LHBANK, MAKRO, … —
  delisted/renamed/dropped coverage, verified by direct probe + a
  slower retry pass).
- Merge rules: SET wins; Yahoo corroborates within ±10d and ~2%
  (cash) / 1% (multiplier); unmatched Yahoo rows kept with
  `source="yahoo"`. 1,726 events corroborated by both sources.

### SET ratio convention (verified against prices)

SET `ratio: "A : B"` means **A existing shares entitled to B new
shares** → `new_per_old = B/A`. Verified: DOHOME XD(ST) "5:1" 2022 =
+20% stock dividend; THREL "61:1" = +1.6% (price did NOT split 62×);
COM7 "1:1" == Yahoo split 2:1. First implementation had it inverted —
fixed before any artifact was produced.

## Total-return series (`<panel>_tr/`)

Per ticker CSV: all original columns + `tr_close` (backward-adjusted;
last valid close == raw close). Adjustment per contiguous segment
(>60 bench-row gaps or detector break dates split segments —
adjustments never cross a basis break):

- cash_dividend D: pre-factor `C_ex/(C_ex+D)`
- stock_dividend mult m: pre-factor `1/m`
- rights_issue R @ P: `(1+R)·C − R·P`, only when in-the-money
  (26 applied / 26 out-of-money skipped)
- same-ex-date buckets combined; XB/XW/XM recorded but not adjusted

Verified numerically: CPALL XD 2026-04-30 (D=1.65): TR return across
ex-date = −0.77% vs raw −4.40% — matches `(C_ex+D)/C_prev − 1`.
COM7 XD(ST) 2022-03-11 (m=2): raw −49.4% → TR +2.4% across the
stock-dividend boundary. THAI: no adjustment crosses the
2021-05-17→2025-08-04 basis break.

Coverage honesty: `total-return-build.json` lists per-panel
`no_ca_symbols` (set50: 1, set100: 1, set_pit: 51 — mostly the
delisted/renamed names above; their `tr_close == close`).

## Series-break detector (`series-breaks.json`)

Per ticker, per panel: interior bench-day gaps classified
`tradable_halt` (≤60 rows), `series_break` (>60 rows or strong
structural CA at any length, or |boundary move| ≥50%),
`long_suspension`, `basis_break_candidate`; tails
`feed_death_suspect`/`delisted_end`; unexplained |ret|≥60% jumps.
`unmarkable_dates` = bench dates inside every series_break — the
missing-close-policy feed.

Counts (set_pit_stocks): 3,953 short_gap, **30 series_break**,
218 unexplained jumps (penny-stock noise, informational),
63 delisted tails, 4 long suspensions.

Canonical cases verified:

- **THAI** 2021-02-24→04-16 (31 rows, −41.2%): `short_gap` — the
  real traded reopen, correctly NOT masked.
- **THAI** 2021-05-17→2025-08-04 (1,021 rows, +216.3%):
  `series_break` → 1,021 unmarkable dates; no CA event needed —
  boundary discontinuity alone classified it.
- **THCOM** tail ends 2026-09-25 (~52 bench rows, under the 60-row
  carry limit): correctly NOT flagged yet — it goes unmarkable under
  v3 in ~1-2 weeks; feed-freshness alerting is the sibling card
  `trading-data-feed-freshness-monitor`.

## Scorer flag

`score_wave1.py --price-mode total-return --series-breaks <json>`:
reads `<panel>_tr/` `tr_close` for price panel P (turnover and
`raw_close` stay raw — liquidity gates are price×volume and must not
see adjusted prices); masks detector `unmarkable_dates` to NaN so
basis-break interiors are unmarkable from day 1 rather than after 60
carried rows. Benchmark legs stay price-return (no index TR series
exists) — disclosed in scorecard `data.notes` and per-metric
`price_mode`/`price_panel_dir`. `score_wave1_pit.py` carries the same
flags; `tr_sensitivity.py` runs the 2×2×2 raw/breaks/TR matrix.

## Results — TR-adjusted sensitivity

### Decomposition: breaks-mask vs TR legs

`score_wave1_pit.py` raw + `--series-breaks` (no TR): pit_set100
−22.4% total / −2.28% CAGR (vs −22.9%/−2.35% committed raw, window
+3d) and pit_set50 −0.9%/−0.08% (vs −1.2%/−0.11%) — **the break mask
is a no-op on today's scores**: no scored position spans a flagged
series_break, and THAI-class gaps were already unmarkable under v3
after 60 carried rows. The mask is a prospective correctness guard
(day-1 unmarkable instead of day-61) plus the `build_total_return`
segmenter input — verified firing on THAI's 1,021 masked dates.

### TR leg (the material effect)

`score_wave1_pit.py --price-mode total-return --series-breaks`
(neglect-liquidity, true PIT universe, 2016-01-04→2026-12-14;
benchmark legs stay price-return):

| universe | leg | total_ret | CAGR | Sharpe | maxDD |
|---|---|---|---|---|---|
| pit_set100 | raw price | −22.9% | −2.35% | −0.03 | −61.3% |
| pit_set100 | raw + breaks | −22.4% | −2.28% | −0.03 | −61.4% |
| pit_set100 | **total-return** | **+25.7%** | **+2.11%** | **+0.21** | **−53.7%** |
| pit_set50 | raw price | −1.2% | −0.11% | +0.08 | −52.6% |
| pit_set50 | raw + breaks | −0.9% | −0.08% | +0.08 | −52.6% |
| pit_set50 | **total-return** | **+47.5%** | **+3.62%** | **+0.30** | **−46.8%** |

Benchmark legs (price-return both runs): set100 +19.5% total /
set50 +24.4%.

Basket-strategy matrix (`tr-sensitivity.json`; retired strategies,
current-constituent universes — survivorship caveat applies):

| strategy | universe | raw total | TR total | raw CAGR | TR CAGR | raw Sharpe | TR Sharpe |
|---|---|---|---|---|---|---|---|
| neglect-liquidity | set100 | +593% | +900% | 19.4% | 23.4% | 1.07 | 1.25 |
| neglect-liquidity | set50 | +310% | +526% | 13.8% | 18.3% | 0.82 | 1.04 |
| liquidity-gated-momentum | set100 | +17% | +142% | 1.5% | 8.4% | 0.18 | 0.48 |
| liquidity-gated-momentum | set50 | +107% | +263% | 6.9% | 12.5% | 0.43 | 0.70 |

(`raw` == `raw_breaks` and `tr` == `tr_breaks` in every row — same
no-op finding as PIT.)

Reading: the ~+49pp total-return swing on the PIT strategy leg is
the dividend accrual the price-return series was missing (~4.5%/yr
cumulative on the picked names — consistent with the 2–4%/yr SET
yield plus these being buy-and-hold dividend names). **Caveat:** the
benchmark stays price-return, so TR-vs-benchmark excess OVERSTATES
true alpha — a fair comparison needs index total-return series
(SET TRI), which do not exist in the repo yet. Honest statement:
"price-return understates the strategy leg by ~4-5%/yr"; the
neglect-liquidity collapse verdict is unchanged in direction (it
moves from clearly-negative to marginally-positive vs a
*price-return* benchmark, not to a demonstrated beat).

Wave-1 scorecard regenerated with the flags
(`wave1-scorecard-tr/`): only `mai-dual-momentum` + `sector-mom12`
are in `wave_1` scope and neither consumes stock panels, so metrics
are identical to raw — the flags are exercised end-to-end but the
basket paths live in `score_wave1_pit.py`/`tr_sensitivity.py`.

## Limitations / follow-ups

- 51 set_pit names have zero CA events (delisted/renamed; Yahoo 404 +
  SET API 404). Their `tr_close == close` — understated TR for those
  names; mostly irrelevant post-delist but matters for PIT-history
  episodes. A SET-API retry after relist or an alternative vendor
  (e.g. SET's own XND history) would close it.
- XB (subsidiary rights) benefit value not modeled — recorded only.
- Rights assumption = full subscription at issue price.
- Yahoo dividend `amount` is taken as THB/share (verified vs SET XD
  amounts within the 2% corroboration band).
- Index total-return benchmarks do not exist — relative comparisons
  remain price-return on the benchmark leg by construction.
- `jump_unexplained` (218 in set_pit) is review-only noise from
  penny-stock volatility; none mask.

## Reproduce

```bash
# on tony-dell, data dir ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data
python3 build_corporate_action_dataset.py --data $DATA \
  --out-jsonl corporate-actions-v1.jsonl --coverage-out ca-coverage.json
.venv/bin/python detect_series_breaks.py --data $DATA \
  --events corporate-actions-v1.jsonl --pit-csv $DATA/set_constituents_pit.csv \
  --out series-breaks.json
.venv/bin/python build_total_return.py --data $DATA \
  --events corporate-actions-v1.jsonl --breaks series-breaks.json
.venv/bin/python tr_sensitivity.py --data $DATA \
  --breaks series-breaks.json --out tr-sensitivity.json
.venv/bin/python score_wave1_pit.py --data $DATA --out <outdir> \
  --pit-csv $DATA/set_constituents_pit.csv \
  --price-mode total-return --series-breaks series-breaks.json
```
