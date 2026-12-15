# God candidate — PIT-native liquidity premium (ALL listed SET names)

Card: `god-pit-native-liquidity-premium` (OPS-2451). Date: 2026-12-15.
Research-only — no live/paper ledger touched. Tony directive
2026-12-14: "card them all, compute is cheap, elimination is quick."

## Question

The retired Neglect/Liquidity God collapsed on true PIT membership
(−22.9% vs +18.3% bench, card `neglect-pit-universe-rescore`) because
the effect — if any — may live **outside** index membership. This run
tests the honest resurrection: rank **all ~290 listed names** in
`set_pit_stocks/` by trailing turnover (no `members_on` gate at all),
so current-constituent lookahead is impossible by construction.
Hypothesis: the bottom-turnover decile/quintile earns a liquidity
premium vs the equal-weight all-universe benchmark.

## Method

`experiments/trading-strategy-eval/score_god_pit_liq.py` — same
contract as `score_wave1.py`/`score_wave1_pit.py`: score =
−trailing median daily turnover (`close*volume`, 252d window / 126 min
periods), month-end close rebalance, equal weight, drift, 0.15% ×
portfolio turnover, flat when <1 eligible. Universe gate = 45-day
liveness on the raw series only. Window 2016-01-04 → 2026-12-14,
2y warmup. Benches: daily EW **mean** and cross-sectional **median**
stock return across the live universe (gross).

Variants: `decile` (bottom 10%), `quintile` (bottom 20%),
`bottom10` (fixed 10, continuity with neglect-liquidity), and decile +
liquidity floors 1M / 5M / 10M / 50M THB/day (executable-size
sensitivity).

Compute ran on tony-dell (gitignored `set_pit_stocks/` lives in the
exec checkout); artifacts pulled into this worktree.

## Results — raw

| variant | total ret | CAGR | Sharpe | maxDD | vs EW bench (+83.5%) |
|---|---|---|---|---|---|
| decile | **+756.7%** | +21.7% | 1.12 | −53.6% | +673pp |
| quintile | +307.6% | +13.7% | 0.89 | −53.3% | +224pp |
| bottom10 | +259.1% | +12.4% | 0.60 | −55.4% | +176pp |
| decile floor 1M | +59.7% | +4.4% | 0.30 | −59.6% | −24pp |
| decile floor 5M | +640.8% | +20.1% | 0.34 | −56.1% | +557pp |
| decile floor 10M | −45.0% | −5.3% | −0.22 | −72.3% | −129pp |
| decile floor 50M | −45.4% | −5.4% | −0.18 | −72.3% | −129pp |

Universe median stock: **−91.4%** total / Sharpe −1.77 / maxDD −91.5%
over the same window — the typical all-listed SET name decays to
near-zero (microcap decay + delistings), so the direction of the
hypothesis looks real. But the headline numbers are not trustworthy:

## Corporate-action contamination — found and scrubbed

`set_pit_stocks` prices are **not adjusted for par changes / splits**.
Verified impossible-under-SET-limits overnight jumps while held:

| date | ticker | move | held in | portfolio day |
|---|---|---|---|---|
| 2018-11-05 | U | 0.04 → 3.12 (**+7,700%**) | decile_floor5m | eq 1.77 → **9.77** (+453%) |
| 2024-11-07 | TRC | 0.15 → 1.49 (9.9×) | decile_floor1m | +46.6% |
| 2026-05-13 | INOX | 0.47 → 4.48 (9.5×) | quintile | +18.1% |

The floor5m "+640%" is **entirely** the U artifact (one day ≈ +453%).
The EW bench itself was artifact-inflated (+83.5% raw). Scrub:
`scrub_god_pit_liq.py` zeroes any single-day |stock return| > 0.35
(SET daily band ≈ ±30%) as a non-trading gap, applied identically to
strategy legs and both benches — **597 cell-days** panel-wide.

## Results — scrubbed (honest read)

| variant | total ret | Sharpe | maxDD | vs scrubbed EW bench (+2.4%) |
|---|---|---|---|---|
| decile | **+75.8%** | 0.40 | −55.2% | +73pp |
| quintile | +52.2% | 0.35 | −54.5% | +50pp |
| bottom10 | +89.2% | 0.39 | −55.9% | +87pp |
| decile floor 1M | +5.8% | 0.11 | −59.6% | +3pp |
| decile floor 5M | −54.9% | −0.31 | −76.2% | −57pp |
| decile floor 10M | −38.9% | −0.17 | −69.2% | −41pp |
| decile floor 50M | −43.3% | −0.16 | −72.3% | −46pp |

Scrubbed decile subperiods vs bench: 2016-18 **+17.2% / +3.9%**,
2019-21 **+157.5% / +53.9%**, 2022-24 **−12.1% / −29.5%**,
**2025-end −35.1% / −9.8%** — beats the bench in three of four
windows but loses badly in the most recent one.

## Basket-Oracle capture (raw, un-scrubbed)

`pit-oracle-replay.json` — canonical closed-position episodes,
0.15%/side net. **Caveat:** episode paths use unscrubbed prices, so
per-position returns carry the same corporate-action contamination;
treat as directional only.

| variant | episodes | actual median | hindsight oracle median | hindsight capture median | constrained capture median |
|---|---|---|---|---|---|
| decile | 110 | +6.04% | +52.39% | +15.5% (mean −26.6%) | +86.8% |
| quintile | 147 | +9.13% | +68.38% | +17.8% (mean −7.9%) | +88.9% |

Top episodes are real microcap moonshots (JTS +718% decile /
+2,435% quintile 2017→2021 — the same JTS that poisoned the
index-member backtest is legitimately in-universe here), but top-5
episodes supply 53–61% of summed episode gross — heavy concentration.

## Verdict — **recommend REJECT**

The PIT-native framing worked as designed (no membership lookahead
possible), and the scrubbed bottom-decile does beat the scrubbed
EW bench (+75.8% vs +2.4%, Sharpe 0.40). But:

1. **Fails the executable-size gate decisively.** Median pick turnover
   ≈ 0.3M THB/day (~$9k). At a 1M THB/day floor the edge is ~flat
   (+5.8% vs +2.4% bench over 11y); at ≥5M floors it is negative.
   The "premium" lives entirely in names too illiquid to trade at any
   real size — it is a stale-price/microstructure artifact, not a
   harvestable factor.
2. **Recent subperiod is negative** (2025-end −35.1% vs bench −9.8%).
3. **Data quality ceiling.** Unadjusted corporate actions contaminate
   both legs; even the scrub is a bound (±35% band also clips rare
   legitimate no-limit resumption moves), and turnover scores are
   computed on unadjusted `close*volume`.

Revisit only if a **corporate-action-adjusted price panel**
(par-change/split adjusted) lands — that would clean both the stock
returns and the turnover ranks, and would also repair the EW bench.

## Artifacts

- `docs/reports/god-pit-liquidity-premium-2026-12-15/` — raw run:
  `pit-scorecard.json`, 7 variant ledgers, bench curves,
  `pit-oracle-replay.json`, `pit-oracle-episodes.csv`, basket
  lots/paths/episodes, `run.log`
- `docs/reports/god-pit-liquidity-premium-2026-12-15-scrub/` —
  scrubbed run: `scrub-scorecard.json`, 7 scrubbed ledgers, `run.log`
- `experiments/trading-strategy-eval/score_god_pit_liq.py` — raw scorer
- `experiments/trading-strategy-eval/scrub_god_pit_liq.py` —
  corporate-action scrub rescore
- `strategy-registry.json` — `god-pit-liquidity-premium` entry
  (status `reject`, decision `recommend-reject` pending Tony)
