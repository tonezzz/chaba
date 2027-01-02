# set-news-sentiment-drift — TRL scored-candidate eval (OPS-3814)

**Card:** `set-news-sentiment-drift` · **Date:** 2027-01-02 · **Source idea:**
`trading-gods-assessment-2026-12-31` · **TRL stage reached:** SCREEN → VERDICT
(reject)

## Hypothesis

Extreme daily SET news sentiment → short-horizon (H1-day-to-H1-week) **drift or
reversal** on the SET index and liquid SET50 names, scored under the full God
contract: rules frozen before scoring, 0.15%/side costs, walk-forward/PIT,
Oracle bound, multiple-testing registration.

## Frozen rules (definition_hash `e1620922a6390dcb`)

- **Signal:** `news_sentiment_set_hist.csv` GDELT daily score s∈[−1,+1],
  2021-01-01→2026-12-13 (2,151 covered rows after `n_headlines==0` masking).
  ffill onto trading calendar + `shift(1)` — sentiment row T usable for
  decisions at close of next trading day only (same lookahead guard as
  `set_backtest.load_sentiment` / `sentiment_overlay_eval.align_sent`).
- **Floor:** |s| ≥ 0.10 — the pre-registered `SENT_FLOOR` placeholder; not tuned.
- **Arms:** `drift-lf` (long s≥+f), `drift-ls` (sign(s)·1[|s|≥f]),
  `rev-lf` (long s≤−f), `rev-ls` (−sign(s)·1[|s|≥f]).
- **Exec:** target at close i → held[i+1] earns close(i)→close(i+1);
  cost 0.0015·|Δheld| on first earnings day (lab convention; LS flip = 0.30%).
- **Window:** decisions 2021-01-05→2026-12-15, equity marked through
  2026-12-17 (position carried through final mark — no phantom exit).
- **Underlyings:** set/set50/set100 index closes (price index) + SET50-PIT-EW
  basket (`set_constituents_pit.csv` membership, `tr_close` returns,
  trailing-252d median turnover ≥50M THB/day, min 126 obs).
- **Scored grid = 21 variants:** 12 index cells + 2 basket cells + 7
  sensitivities (next-open ×4, floor {0.05,0.20} ×2, cost×2 ×1).
  → `cumulative_scored_variants += 21` for the registry-sync path.

Script: `experiments/trading-strategy-eval/set_news_sentiment_eval.py`
(reproduce: `--data ~/CascadeProjects/chaba-data/gold-thb-usd-causality/data
--out docs/reports/trading-strategy-eval/set-news-sentiment-drift-2027-01-02`).

## Results — all 21 cells negative net except one marginal sensitivity

| cell | total % | CAGR % | Sharpe | maxDD % | bench % | cost drag % |
|---|---|---|---|---|---|---|
| **rev-ls@set (canonical)** | **−3.53** | −0.60 | **−0.098** | −16.0 | −4.44 | 29.3 |
| rev-ls@set50 | −6.89 | −1.19 | −0.192 | −16.4 | +2.62 | — |
| rev-ls@set100 | −7.01 | −1.22 | −0.193 | −16.9 | −1.15 | — |
| rev-lf@set | −3.48 | −0.59 | −0.140 | −15.7 | −4.44 | — |
| rev-lf@set50-pit-ew | −0.26 | −0.04 | −0.009 | −17.7 | +3.75 | 10.0 |
| drift-lf@set | −32.92 | −6.49 | −1.460 | −33.7 | −4.44 | 19.4 |
| drift-lf@set50 | −31.08 | −6.07 | −1.398 | −31.8 | +2.62 | — |
| drift-lf@set100 | −30.77 | −6.00 | −1.357 | −31.4 | −1.15 | — |
| drift-lf@set50-pit-ew | −23.00 | −4.30 | −0.903 | −23.0 | +3.75 | — |
| drift-ls@set | −43.64 | −9.19 | −1.520 | −44.3 | −4.44 | — |
| drift-ls@set50 | −41.64 | −8.66 | −1.414 | −42.2 | +2.62 | — |
| drift-ls@set100 | −41.60 | −8.65 | −1.394 | −42.2 | −1.15 | — |
| rev-ls@set next-open | −5.10 | −0.88 | −0.144 | −13.8 | −4.44 | — |
| rev-ls@set floor=0.05 | −28.54 | −5.49 | −0.573 | −39.3 | −4.44 | — |
| **rev-ls@set floor=0.20** | **+2.39** | +0.40 | **+0.220** | −3.0 | −4.44 | 4.8 |
| rev-ls@set cost×2 | −28.02 | −5.38 | −0.880 | −33.7 | −4.44 | 58.5 |
| drift-lf@set next-open | −31.37 | −6.13 | −1.366 | −32.1 | −4.44 | — |
| drift-ls@set next-open | −42.62 | −8.92 | −1.500 | −42.9 | −4.44 | — |
| rev-lf@set next-open | −2.91 | −0.49 | −0.123 | −11.8 | −4.44 | — |

(remaining next-open cells for set50/set100 were not in the frozen grid —
next-open sensitivity was declared on set.csv only.)

## The signal is real — and uninvestable at 15bps/side

Gross-vs-net decomposition is the finding:

- **rev-ls@set: gross +29.2% → net −3.5%** (cost drag 29.3% of book,
  195 turnover units over 5.95y, 194 position changes).
- **rev-lf@set50-pit-ew: gross +10.2% → net −0.3%** (cost ~10%).
- **drift-lf@set: gross −18.6%** — the follow-the-news direction is
  anti-predictive even before costs.

Diagnostics on 1,440 covered decision days (not scored variants):

- Pearson IC(sent, fwd-1d ret) = **−0.030**; Spearman −0.024 → weak but
  correctly-signed contrarian effect at the daily horizon.
- fwd-1d mean after |s|≥0.10 extremes: **+0.080% after bearish extremes**
  (reversal up), **−0.109% after bullish extremes** (reversal down); fwd-5d
  means ≈ 0 — the edge is a 1-day effect, not week drift.
- Sentiment lag-1 autocorr ρ=0.88 → n_eff ≈ 90 days; even gross significance
  is thin.

## Verdict: **reject**

1. Every canonical cell loses money net of costs; canonical Sharpe −0.098.
2. Drift arm is decisively dead (gross-negative — extends OPS-2290/OPS-2456
   NULL findings from direction/gate tests to full book scoring).
3. Reversal arm's gross edge (~+29%/6y index, ~+10%/6y basket) is entirely
   consumed by 0.15%/side turnover — ~10–20bp/trade edge vs 15–30bp
   round-trip cost. Not investable under the mandated cost model.
4. Sole positive cell (floor=0.20 sensitivity, +2.4%/Sharpe 0.22) fails
   multiple-testing (1 of 21), decays IS→OOS (0.66→0.16), and its canonical
   floor sibling is negative — classic MTC trap, not a candidate.
5. Consistent with `set_backtest_results.json` H_sent_solo
   (Sharpe −1.2..−1.6, drift direction) scored earlier on the same data.

**Re-entry path (documented, not proposed now):** only a cheaper execution
venue (basket-level netting / lower per-side cost) could make the gross
reversal edge investable — that needs a new card with a different cost
model, not a parameter tweak.

## Caveats

- **Construct seam:** GDELT hist scorer ≠ live `news_sentiment_set`
  lexicon/llm scorer (~20 covered days). Live-construct retest = forward
  accumulation per OPS-2456; this artifact scores the pre-registered
  construct only.
- Index legs use **price index** (no SET TR series exists) — dividend drag
  ~1–2%/yr hits signal and benchmark equally.
- Basket leg is **long/flat only** — LS stock leg deferred (needs SBL
  borrow modelling). Basket liquidity gate warms up over the first ~126
  trading days of the window (turnover panel reindexed to the eval
  calendar) → H1-2021 basket cells run thin/flat; affects signal and
  benchmark equally (conservative).
- Cost model = `flat-15bps-side` screen convention; `cost-model-v2`
  per-name Amihud not applied at screen stage.
- Stress episodes 2014/2015/2020 = `no-coverage` (tape starts 2021);
  bear-2022 (net −3.9%, maxDD −5.1% vs SPX −20.0%/−25.4%) and
  set-2024-25-political (net −5.2%, maxDD −16.0%) replayed — the book was
  mostly flat through both.

## Artifacts

- `scorecard.json` — `trading-strategy-scorecard/v1`, validates clean via
  `score_wave1.validate_scorecard()`; status=reject, verification=verified
  (window ends 2026-12-16 < 2027-01-02 freeze; rules parameter-free).
- `results.json` — all 21 cells + diagnostics + meta.
- `ledgers/ledger_<cell>.csv` — daily position/NAV ledgers (14 canonical cells).
- `tapes/` + `stress-replay.json` — position tapes + frozen-catalog replay.
- `registry-entry.json` — **proposed** registry block (status=reject,
  `scored_variants=21`); `strategy-registry.json` NOT edited — verdict goes
  through the registry-sync/milestone path per card constraint.
- TRL stage artifacts: `docs/reports/trading-lifecycle/set-news-sentiment-drift/stage-{0,1}.json`.
