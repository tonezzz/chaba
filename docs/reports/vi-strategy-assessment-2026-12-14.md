# VI strategy assessment — is there an edge, where, and would it survive real money

Date 2026-12-14. Advisory only. No code, weights, gate or paper book changed by this document.
Scope: the TH VI-Quant strategy (vi-score.py → vi-paper.py) and the US pilot (vi-us-*), assessed
from the reports dated 2026-12-12..2026-12-14.

Numbers carry their source in square brackets. Source keys are resolved at the bottom.
Every number below was read out of the named file; the three headline numbers were re-derived
from the JSON in the method note (§10).

---

## 1. What the strategy is

It is a six-pillar fundamental rank score on the 80 most liquid SET names, turned into a 6-name
equal-weight book by an absolute score-plus-margin-of-safety gate, rebalanced quarterly, and
tracked on paper. Pillars and weights are hard-coded: profitability 20, earnings consistency 15,
balance sheet 20, moat proxies 15, owner alignment (insider + dividend) 10, valuation/MOS 20
[score-py:710-713]. Intrinsic value is a Phase-0 heuristic — average 3-year owner earnings per
share divided by a required yield of 9% for TH (7% US), earnings-based IV also computed, the
lower of the two used [score-py:24-28]. The gate is one boolean:

```python
GATE_SCORE = 60.0
MOS_RATIO = 0.77
...
m["mos_flag"] = bool(iv and px <= MOS_RATIO * iv)
...
gated = [r for r in results if r["score"] >= GATE_SCORE and r["mos_flag"]]
```
[score-py:67-68, 867, 889-890]

So the rule literally is: score ≥ 60 AND price ≤ 0.77 × IV (a 23% discount). The paper tracker takes
all gate-passers when there are ≥ 5, else the top quintile of the score distribution, sizes them
equal-weight, and benchmarks against the equal-weight mean of the same scored universe [paper-py:439-449].
Kill criteria, evaluated each refresh and persisted in the ledger: two consecutive refreshes trailing
that equal-weight universe, OR live score-vs-forward Spearman ≤ 0 for two or more refreshes
[paper-py:31-36, 1803-1817].

Two things follow immediately and drive everything below.

1. The thing that has been *backtested* is the **rank score's top quintile** — 16 equal-weight names,
   14% quarterly turnover [eval:9-23]. The thing that *runs* is the **absolute gate** — 6 names, ~100%
   turnover at inception [ledger:periods[0]]. They are not the same strategy, and they do not produce the
   same number (§5).
2. The gate is binary on a heuristic IV. One wrong share count turns the IV into nonsense (§4).

---

## 2. Does it have edge?

Same harness, same 17 quarterly portfolio periods (2022-06-30 → 2026-06-30, 4.25y), 79 of 80 names
fetched, cost 0.15% round-trip [eval-j:n_universe/n_fetched/score_dates]. Ranked by net excess CAGR:

| strategy | IC 12m (t) | ICIR | Q5−Q1 12m | net excess CAGR | Sharpe | maxDD | turnover/q | DSR |
|---|---|---|---|---|---|---|---|---|
| dividend-owner | 0.207 (9.1) | 2.42 | +15.4% | **+16.3%** | 1.27 | −12.6% | 38% | 0.90 |
| vi-v1-no-quality | 0.257 (8.4) | 2.23 | +23.4% | **+13.3%** | 1.23 | −9.9% | 13% | 0.89 |
| valuation-only | 0.224 (6.0) | 1.61 | +15.6% | **+10.1%** | 1.01 | −13.0% | 16% | 0.78 |
| vi-v2 | 0.188 (6.5) | 1.74 | +8.6% | **+8.6%** | 0.95 | −12.9% | 14% | 0.75 |
| vi-v1 (production) | 0.187 (6.7) | 1.78 | +8.8% | **+6.7%** | 0.86 | −12.3% | 14% | 0.68 |
| random-control | 0.025 (1.0) | 0.26 | +2.1% | **+2.7%** | 0.45 | −32.6% | 85% | 0.33 |

[eval-j:results[].horizons["12"], portfolio_sim, stats]

The same table is in [eval] and reproduces exactly; `vi-v1` 12m IC 0.1875, t 6.66, Q5−Q1 +8.77%.

**Read the bottom row first.** The random control — a seeded hash reshuffled every quarter through the
identical quintile/book/cost path [evaluate-py:142-144] — earns **+3.2% gross and +2.7% net excess**

[eval-j:random-control portfolio_sim]. That is the luck floor, and it is not zero. So:

- vi-v1's +6.8% gross is **+3.6pp above luck**, +4.0pp net of cost.
- dividend-owner's +16.6% gross is +13.4pp above luck.
- **A large slice of the headline is luck:** +2.7pp of vi-v1's +6.7% net excess (40%) and +2.7pp of
  dividend-owner's +16.3% (17%) sits inside what a seed-assembled random book of the same 80 names
  produced.

**And no row is decision-grade by the report's own bar.** The report states the requirement:
CI p5 > 0 AND DSR ≥ 0.95 AND a positive paired diff vs both baselines [eval:107]. Measured:

| strategy | boot CI p5 | DSR | paired diff vs random [p5,p95] | sign p vs random |
|---|---|---|---|---|
| dividend-owner | +8.5% | 0.90 | [+2.8%, +22.8%] | 0.143 |
| vi-v1-no-quality | +7.1% | 0.89 | [+0.6%, +19.0%] | 0.629 |
| valuation-only | +2.2% | 0.78 | [−5.0%, +18.0%] | 0.629 |
| vi-v1 | −0.01% | 0.68 | [−6.6%, +12.7%] | 0.629 |

[eval-j:stats.boot_excess_ci, stats.sharpe.dsr, stats.paired_vs_random_control]

**Every DSR is below 0.95. No strategy passes.** vi-v1's own confidence interval starts below zero.
The paired sign test is the brutal one: vi-v1 beats the random control in 10 of 17 quarters
(p = 0.63) — indistinguishable from a coin. dividend-owner is best at 12 of 17 (p = 0.14), still
not significant. The multi-testing note matters too: DSR is corrected for the 13 strategies in this
one run, but *every variant ever tried informally is also a trial* and is not in N [eval:116].

### How much of the headline is beta

Re-derived from the sim's per-quarter series (method note, cmd 3): vi-v1 has **beta 0.70 to the
equal-weight universe, correlation 0.94, regression alpha +1.93%/quarter (t 2.97 over 17 quarters,
R² 0.88)**. Down-capture −1.43% per down quarter vs the universe's −4.59% (11 quarters); up-capture
+11.69% vs +13.53% (6 quarters). The excess is a **down-capture result**, not an up-market stock-picking
result: it makes most of its money by falling less in a universe that fell in 11 of 17 quarters.

That single sentence explains the annual excess path, which is the most important table in this document:

| year | vi-v1 excess | dividend-owner | vi-v1-no-quality | valuation-only | random-control |
|---|---|---|---|---|---|
| 2022 | +7.5pp | +16.6pp | +7.2pp | +1.0pp | +6.4pp |
| 2023 | +8.9pp | +13.3pp | +11.7pp | +14.6pp | +0.7pp |
| 2024 | +8.8pp | +13.2pp | +14.4pp | +10.8pp | −5.0pp |
| 2025 | +2.3pp | **+34.2pp** | +18.4pp | +16.9pp | +11.3pp |
| 2026 (2q) | **−1.9pp** | **−6.9pp** | +3.5pp | −1.7pp | +3.7pp |

[eval-j:raw_series[*].sim, compounded per calendar year]

vi-v1 delivered +8 to +9pp a year for three years and then **+2.3pp in 2025 and −1.9pp in 2026**.
That is not a wobble; it is the excess going to zero and through it, in the last six quarters.
And the #1 strategy's whole claim to the top of the table is one year: 2025 alone is **61.6pp of
dividend-owner's 108pp cumulative excess — 57% of its total edge in four quarters**, followed by
−6.9pp in 2026 [eval-j:raw_series dividend-owner].

So the honest answer to "does it have edge": **a real, explainable, defensive tilt with a measurable
in-sample alpha — and an excess that has decayed to zero over the last six quarters, on a sample whose
effective size is about four annual bets.**

The 17 quarters are not 17 observations. Forward windows overlap, and the report's own caveat says
t-stats are optimistic [eval:114-115]. Four and a quarter years is the entire evidence base.

---

## 3. Where the edge comes from, and where it decays

### 3.1 The 2025/2026 IC says the same thing as the excess

IC by calendar year at 12m for vi-v1: 2022 +0.157, 2023 +0.223, 2024 +0.262, **2025 +0.070**

[eval-j:vi-v1.horizons.12.ic_by_year]. Even the 12m IC, the number the headline quotes, halves in 2025.

The short horizons are already printing 2026: vi-v1 IC 3m **+0.031** (2 dates) and 6m **−0.028**
(1 date) [eval-j:vi-v1.horizons.3/6.ic_by_year]. Against a random control printing **+0.153 (3m) and
+0.180 (6m)** in the same quarters. Two dates is not proof; it is a warning that the score is no
longer above the noise floor. It is consistent with the excess table above.

### 3.2 The sector autopsy: the edge is a two-sector bet

Financial Services carries ρ = +0.353 and an +18.1pp median-split spread; Industrials ρ = +0.228,
+18.9pp. Financials are **34% of all top-quintile picks**. Drop Financials and the baseline Q5−Q1
spread collapses from **+8.9pp to +3.2pp**; drop Industrials, +5.0pp [sector].

Inside three sectors the score is flat to **inverted**: Consumer Cyclical ρ = −0.169, Utilities
−0.175, Real Estate −0.153 [sector]. The score has no edge at all across half the market. It has an
edge on cheap solvent Thai banks and industrials, and that is the strategy: *long cheap banks.*

There is no sector cap in the live rule [paper-py:39-43]. The paper book demonstrates the
concentration: of 6 holdings, 3 are property/finance (SIRI, SPALI, AEONTS) plus BBL — 4 of 6 in
financials/property, 67% of NAV [ledger:periods[0].selected].

### 3.3 The dividend pillar is doing most of the work

Decomposing forward 12m returns into dividend return and price return: the score's Spearman against
**dividend return is 0.52**, against price return 0.122, against total return 0.161. Dividends are
**41% of the Q1−Q5 spread** [div]. The score is substantially a dividend-yield sort. That is coherent:
Thai banks and utilities pay, and the owner-alignment pillar (10 points) is half dividend consistency.

dividend-owner ranks #1 at +16.3% [eval-j]. But per §2, 57% of that is 2025, and 2026 is −6.9pp.

### 3.4 The quality pillars are negative — that part is settled

quality-profitability: IC12 **0.023 (t 0.7)**, net excess **−2.7%**. consistency-only: IC12 **−0.022**,
quintile spread **−8.2%** (inverted), net excess **−12.0%** [eval]. Consistency's bootstrap CI is
**entirely negative, [−19.0%, −5.6%]** [eval-j:stats]. Dropping all three quality pillars
(profitability + consistency + moat, 50 of 100 weight) yields vi-v1-no-quality at **+13.3% net vs
vi-v1's +6.7%**, with the best Q5−Q1 (+23.4%) and the smallest drawdown (−9.9%) [eval].

**One genuine tension, resolved:** the replay's component ablation says neutralizing
earnings_consistency is the *worst* TH variant (+5.3pp vs baseline +19.7pp) [abl]. Both are true and
they measure different things: consistency is a bad *rank signal* across the universe and a useful
*tail filter* inside the gate-passers. Treat consistency as a veto, never as points.

### 3.5 Momentum does not rescue it, and scope is not free

Adding momentum to the score is monotonically negative: within the score-top half, the combined
score+momentum quintiles run +9.4%, +3.8%, −0.4%, +4.1%, +1.4% with excess −1.8, −7.9, −10.7, −9.4,
−13.5pp [mom]. Standalone mom-12-1 scores +7.9% net [eval] but that is a different, high-turnover
book (38%/q) and it prints +21.0pp in 2026 only — a regime bet, not a pillar.

And the edge is **not scale-free**. The same live rule on the same dates, region-correct benchmark,
0.4% round-trip cost:

| replay universe | total return | benchmark | excess | CAGR | maxDD | Sharpe |
|---|---|---|---|---|---|---|
| core-80 (liquid) | +46.1% | +26.4% | **+19.7pp** | +9.4% | −12.8% | 0.63 |
| all-150 (union) | +6.7% | +17.1% | **−10.3pp** | +1.6% | −34.0% | 0.17 |
| mid-70 (mid-cap) | −11.4% | +6.3% | **−17.6pp** | −2.7% | −48.1% | −0.00 |

[mid:vi-replay-midcap-{core80,all150,mid70}-2026-12-14.json stats]

Extending to mid-caps **destroys** the edge: −17.6pp against its own benchmark, −48% max drawdown. The
strategy works on the most liquid 80 names and nowhere else. Since that 80 is built from *today's*
turnover ranking, the liquid-80 result also carries the harshest survivorship filter in the whole
stack — the winners are the ones still liquid [sector caveats; backtest caveats].

### 3.6 The risk layer is not validated either

The forensic flags (Layer 1.5) are additive and not wired into selection [flags]. Backtested against
forward returns they run **backwards**: the "no flags" bucket averaged **−3.2%** fwd 12m with excess
**−14.1%** vs benchmark (n=638), while flagged names did *better* — "medium" severity +18.0%
(+2.9% excess, n=177), "high" +10.0% (−3.7% excess, n=250) [flags-bt]. Whatever the flags are
detecting, it is not underperformance. Keep them advisory and do not gate on them — which is exactly
what the code does today.

---

## 4. TH vs US: what the US pilot actually proves

**So far: a working data pipeline and no evidence.** Precisely:

| surface | state | evidence |
|---|---|---|
| US rule pass (2022-06..2026-09) | +23.4pp vs US scored universe, 0.4% cost — but 8 of 18 quarters fired the *top-quintile fallback*, not the gate | [us-rep], [abl] |
| US live gate | 3 of 85 pass (CMCSA, BKNG, T); after degenerate flags **2 eligible** — below the 5-name minimum, so the gate *cannot run* | [us-val], [us-paper] |
| US shadow book | 14 names by top-quintile fallback, mark-only, NAV $100,000, **0 completed periods, all returns 0.0%** | [us-pap], [us-pap-j] |
| US replay quintile-only | **−5.0pp** — worse than the universe | [abl] |
| Scorer agreement | Spearman 0.55 vs the dispatch variant; v1-vs-v2 0.897 on identical EDGAR data | [us-val] |
| IV integrity | 16 of 85 degenerate (85-name overlap); on the 486-name eToro scan BKNG/ERIE/FOX/FOXA pass the gate with near-zero P/IV — FOX/FOXA IV **$61.6bn/share** (units error), ERIE 0.04, BKNG IV 2272 vs px 155 | [us-pap], [etoro] |

Two conclusions. First, the US "19 gate-passers of 486" [etoro] is not a shortlist, it is a share-count
bug with a score attached — an IV of $61.6bn per share is a units error. On the 85-name overlap the
three raw gate-passers include BKNG, whose IV ($2,272 vs price $155) is the same units artifact; the
degenerate pass flags it and leaves only CMCSA and T eligible — **2 of 85**, below the 5-name minimum
[us-val], [us-pap]. Second, the US sleeve has **zero live quarters**. It is a plan with a validated
adapter (EDGAR, PIT-capable, better than Yahoo) [us-ext], and an unvalidated scorer on US fundamentals.

The +23.4pp US replay is not a reason to deploy. It is a reason to test, and only after the IV path is
fixed — and note the same replay says the *gate* is what works in the US (quintile-only is −5.0pp),
which is the exact configuration the US universe cannot fill.

---

## 5. Coherence: do the three surfaces agree?

They agree on direction and **disagree on magnitude by 13pp**, and each has a concrete hole.

| surface | claim | number | hole |
|---|---|---|---|
| vi-eval scoreboard | production score's top quintile | vi-v1 +6.7% net excess, DSR 0.68 | rank score, 16 names, 14% turnover — *not* the live config |
| rule replay | live absolute gate + MOS | +19.7pp, Sharpe 0.63 | rank-score obs universe, 0.4% cost, survivorship; treats "score" as the backtest rank score |
| paper book | the actual rule, live | NAV 998,497.77, **−0.15%**, kill "alive" 0/2 | **one day old, zero comparisons, all zero returns** |

Named contradictions:

1. **+6.7% vs +19.7pp is not one strategy.** Both are labelled the VI rule. They differ in score
   semantics (rank-combo in vi-evaluate vs `vi-score.py`'s absolute saturating formula in the replay —
   the paper report itself warns that "the backtest validated RANK-based scores; this tracker selects
   on vi-score.py's absolute Phase-0 score+gate" [paper:70]), in book size (16 vs ~7), and in cost
   (0.15% vs 0.4%). Anyone quoting +19.7pp and anyone quoting +6.7% are quoting different instruments.
2. **"alive" is vacuous.** The ledger's kill state `alive, trail_streak 0/2` reflects **one refresh**
   written as two same-day periods with zero return [ledger:periods]. The first real test is the
   2027-02-15 refresh [jobs:vi-paper-refresh `on_calendar`]. No kill criterion has ever been evaluated.
3. **The watchlist and the scorer cover different names.** TOA.BK and SYNTEC.BK are open `watch`
   verdicts with live price triggers [verdict], but **neither is in the 79 scored names**
   [ledger:scores]. The human layer is watching names the quant layer does not see.
4. **The verdict report cannot see its own book.** Its SYNTEC peer table lists `SIRI.BK — score —, gate
   None` [verdict:35], while the paper book holds SIRI at 62.3, same day [ledger]. A scoring join is
   broken between two surfaces shipped in the same pipeline.
5. **The gate excludes the top of its own ranking.** PTTEP scores 80.4 — highest in the universe — and
   is not in the book; the 6 holdings run 60.5..74.3 [ledger:scores, periods[0].selected]. The MOS leg is
   binding and is what keeps the best-scoring names out. That is by design, and it is also the leg the
   ablation says costs ~10pp *as a score component* while *helping* as a gate: `no-mos` → +10.0pp
   (worse than +19.7), `nc-valuation` → +29.4pp (better) [abl]. Translation: the binary IV gate pays;
   20 points of valuation on top of it double-counts cheapness and costs ~10pp.
6. **Valuation looks great standalone and bad in the live rule.** valuation-only ranks 3rd (+10.1%,
   IC 0.224) [eval] yet neutralizing the valuation *component* improves the live rule by +9.7pp [abl].
   Both true — standalone cheapness ranks returns; inside a gated book it dilutes the dividend/owner
   tilt. Do not "add more valuation" to fix the score; remove the double count.
7. **Auto-promotion can swap the live selector on four quarters of mark-only evidence.**
   `PROMO_MIN_REFRESHES = 4` with `AUTO_PROMOTE = True` [paper-py:179-184]. Earliest firing:
   2027-11-15. That is a lower evidence bar than the eval report's own DSR ≥ 0.95 requirement, applied
   by machine, to the book of record.

Coherence verdict: the *direction* is consistent across all three surfaces — a small, sector-concentrated
TH edge that decayed in 2025-2026 and is unproven live. The *magnitudes* are not compatible and the
two lowest-cost surfaces (watchlist, US) are the least wired-in.

---

## 6. Cost realism

The backtests assume 0.15% round-trip (eval) and 0.4% (replay). Reality:

- **eToro**: spread-not-commission, **0.5–1% round-trip on US stock CFDs**, ~1.5%+ crypto, plus
  overnight financing on leverage [etoro].
- **Thai SET via a Thai broker**: roughly **0.15% per side + 7% VAT ≈ 0.32% round-trip** before bid-ask —
  i.e. the eval's 0.15% assumption is about half the realistic number. (Assumption stated; no
  broker-fee SSOT exists. Anchor: the closest documented rail, Webull TH at 0.10%/side plus FX spread
  [us-exp:80].)
- **The paper book's first trade**: 1,500 THB of the 1,000,000 NAV = 0.15%, exactly the assumption
  [ledger:periods[0]]. At a realistic 0.32–1% the same first rebalance costs 3,200–10,000 THB.

Cost sensitivity is mostly **not** the binding constraint — because turnover is low:

| strategy | turnover/qtr | cost drag per +0.15% RT | excess @0.15% | @0.30% |
|---|---|---|---|---|
| vi-v1 | 14% | ~0.09pp CAGR | +6.67% | +6.58% |
| dividend-owner | 38% | ~0.26pp CAGR | +16.31% | +16.04% |

[eval:69-85, eval-j portfolio_sim.net]

Doubling cost moves vi-v1 by 0.09pp a year. Even at 1% round-trip vi-v1 keeps ~6.2% — the edge is not
fragile to cost **at 14% quarterly turnover**.

The fragility is in the *live book's* turnover, not the tested one. A 6-name equal-weight book that
fully rebalances each quarter pays 4 × round-trip a year against a +6.7%/yr edge:

| round-trip cost | annual cost at 100%/qtr turnover | net excess left |
|---|---|---|
| 0.32% (TH broker) | 1.3% | 5.4%/yr |
| 0.5% (eToro low) | 2.0% | 4.7%/yr |
| 1.0% (eToro high) | 4.0% | 2.7%/yr |

**Holding period required:** the edge is ~1.7% per quarter gross. At 1% round-trip a full quarterly
turn costs 1.0% of that 1.7% — **60% of the edge gone before any alpha decay**. Hold two quarters and
the per-quarter cost halves to 0.5%, keeping 1.2% of the 1.7%. At 0.32% a full quarterly turn costs
0.32% against the 1.7% edge — under a fifth. So the rule that survives cost is *low-turnover, 10-16
names, hold ≥2 quarters* — the eval's tested configuration (14%/qtr), not the 6-name full-rebalance
paper book. Cost does not kill the TH strategy; it takes two-thirds of it from a 6-name book turning
over every quarter at 0.5–1% round-trip spreads.

For the US at eToro 0.5–1%: the 14-name fallback book rebalances quarterly and the US replay's
+23.4pp was earned at 0.4% cost [abl]. At 1% RT that replay would lose roughly 1.6pp/yr — survivable,
but on a strategy with a −5.0pp quintile-only result and zero live quarters, it is a second-order
issue behind "is there an edge at all".

---

## 7. Falsifiers — what would tell us the edge is gone

Each is measurable on data the stack already produces. Any one of these firing retires the strategy;
none needs a new pipeline.

1. **Two consecutive paper refreshes trailing the equal-weight TH universe** → the tracker's own kill
   rule fires. Measure: `docs/reports/vi-paper-ledger.json` → `kill.trail_streak` reaching 2 at the
   2027-02-15 / 2027-05-15 refreshes. Current state 0/2 with zero comparisons [ledger], so this is
   the first honest test.
2. **vi-v1 12-month IC below 0.10 in a fresh evaluation window** — 2025 already printed **+0.070**
   [eval-j]. A rerun keeping 2025-2026 in the 0.03–0.07 band means the rank edge is inside the random
   control's 2026 prints (+0.153 / +0.180).
3. **The down-capture advantage disappears.** If the portfolio's mean return in down quarters stops
   beating the universe by ≥ 2pp (now −1.43% vs −4.59%) [eval-j raw_series], the entire excess was the
   defensive/beta tilt and nothing else. Single table: recompute up/down capture.
4. **dividend-owner/dividend-owner-style weighting posts a second negative year** (2026 is −6.9pp).
   If 2027 is also negative, 2025 was a one-off energy/dividend melt-up and the reweighting card's
   central premise is void.
5. **Realized spread on the live book exceeds 0.5% round-trip.** At full quarterly turnover that is
   >2%/yr of a +6.7% edge; at 1% the edge is gone before alpha decay (see §6).

---

## 8. Verdict

**Not deployable for real money, TH or US.** TH is a paper-only story with an explainable defensive/
dividend tilt, a decayed excess (−1.9pp in 2026) and four effective annual observations; US has zero
live quarters, an unfillable gate (2 eligible of 85) and a broken IV path. Deploy when all three hold:

1. **Two clean independent quarters.** 2027-02-15 and 2027-05-15 paper refreshes with the book at or
   above the EW TH universe, kill streak 0, and no stale/zero marks [ledger, jobs:vi-paper-refresh].
2. **A statistical pass, not a ranking.** A slice-4/5 rerun with non-overlapping or block-bootstrap
   windows showing vi-v1 or the reweighted candidate at **DSR ≥ 0.95** and **paired diff vs random
   p < 0.05** [eval:107]. Nothing clears this today (best DSR 0.90).
3. **A book that matches what was tested.** 10-16 names, sector cap, hold ≥ 2 quarters, and cost
   modelled at the real rail (0.32% TH / 0.5-1% eToro), not 0.15% [eval, etoro, §6].

Until then: the live paper book is accumulation-only evidence. That is not a criticism of it — it is
the correct instrument, one day into its job.

---

## 9. Next steps (ranked)

1. **Put the two evidence-backed strategies into the live shadow race.** `vi-v1-no-quality` (+13.3%,
   best 2026 excess at +3.5pp) and a dividend-weighted variant are *not* among
   `SHADOW_VARIANTS` — the race currently tracks v2 / sector-cap / top-6 / v3-nocheap only
   [paper-py:126-140]. Add them there; zero risk to the live book, and it is the only place they can
   accrue forward evidence. Card: `vi-score-reweight-evidence-based` (open, high priority).
2. **Charge the real cost in the paper tracker.** Change the 0.15% assumption to the 0.4% the replay
   uses (and record the rail assumption per refresh). Reason: 0.15% is about half a realistic Thai
   round-trip and one-third of eToro's low end, and the book currently rebalances ~100% at inception
   [ledger]. Card: `vi-paper-quarterly-refresh-job-ssot-jobs-d71b35`.
3. **Fix the null before trusting any ranking.** The random control reshuffles 85%/quarter with beta
   1.21 [eval-j raw_series], so it is not the right null for a 14%-turnover book. Add a seeded
   *persistent* random book (matched turnover) to `STRATEGIES` in `vi-evaluate.py` and re-read the
   paired diffs. Reason: the current null overstates the noise via concentration and understates it
   via reshuffling — either way we do not know the bar. Card: `vi-quant-hybrid-stock-framework-phase-0-77135e`
   follow-up / new eval card.
4. **Reconcile the watchlist with the scorer.** TOA.BK and SYNTEC.BK carry live triggers but are not in
   the 79 scored names, and the verdict report cannot find SIRI's score it is simultaneously tracking
   [verdict:35, ledger]. Either score the watchlist names or label them "human-only, unscored". Card:
   `vi-verdict-calibration-loop-watch-trigge-50757d`.
5. **Freeze the US sleeve until the IV path is fixed.** No live quarters, 2 of 85 eligible, and IVs of
   $61.6bn/share passing the gate [us-pap, etoro]. Fix the share-count/units path and re-run the
   degenerate-flag pass before any more US build. Card: `vi-us-extension-build-edgar-adapter-universe-sector-ov-9f3a1c`
   (backlog) — do not start it until the IV units are verified.

Do **not** do: bump valuation weight (double-counts the MOS gate, §5.6), add momentum (§3.5), gate on
forensic flags (§3.6), or expand to mid-caps (§3.5). The reports point away from all four.

---

## 10. Method note — re-derivation (verify, don't parrot)

Repo state: branch `master`, 1 commit behind `origin/master` at read time, with pre-existing untracked
work. Nothing was pulled, rebased, stashed or committed; only the two files of this deliverable were
written. `data/vi-score/` caches are **absent** in this checkout — every number here comes from the
committed `docs/reports/` JSON/MD, not from the caches.

Three headline numbers re-derived from `docs/reports/vi-eval-2026-12-14.json`:

**Command 1 — random-control excess, vi-v1 net excess, Sharpe, maxDD, turnover**
```
$ python3 -c "
import json; d=json.load(open('docs/reports/vi-eval-2026-12-14.json'))
g={r['id']:r for r in d['results']}
for s in ('random-control','vi-v1','dividend-owner'):
    ps=g[s]['portfolio_sim']; print(s,'net0.15=%+.3f%% gross=%+.3f%% sharpe=%.3f maxdd=%.3f turn=%.1f%%'%(ps['net']['0.0015']['excess']*100,ps['excess_cagr_gross']*100,ps['sharpe_q_ann'],ps['max_drawdown']*100,ps['mean_turnover']*100))
"
random-control net0.15=+2.660% gross=+3.205% sharpe=0.454 maxdd=-32.590 turn=85.0%
vi-v1 net0.15=+6.671% gross=+6.764% sharpe=0.863 maxdd=-12.342 turn=14.2%
dividend-owner net0.15=+16.309% gross=+16.574% sharpe=1.265 maxdd=-12.590 turn=37.9%
```
Matches the scoreboard's +2.7% / +6.7% / +16.3%, Sharpe 0.45/0.86/1.27, maxDD −32.6/−12.3/−12.6%.

**Command 2 — vi-v1 12m IC and quintile spread**
```
$ python3 -c "
import json; d=json.load(open('docs/reports/vi-eval-2026-12-14.json'))
g={r['id']:r for r in d['results']}
h=g['vi-v1']['horizons']['12']; print('IC12 mean=%.4f t=%.2f Q5Q1=%+.2f%%'%(h['ic_mean'],h['ic_t'],h['spread_q5_q1']*100))
"
IC12 mean=0.1875 t=6.66 Q5Q1=+8.77%
```
Matches the scoreboard's 0.187 / t 6.7 / +8.8%.

**Command 3 — beta, down-capture and per-year excess (§2), from the raw quarterly series**
```
$ python3 -c "
import json,statistics as st,math
d=json.load(open('docs/reports/vi-eval-2026-12-14.json'))
s=d['raw_series']['vi-v1']['sim']; p=s['port']; b=s['bench']; dt=s['dates']
beta=sum((x-st.mean(p))*(y-st.mean(b)) for x,y in zip(p,b))/sum((y-st.mean(b))**2 for y in b)
dn=[(x,y) for x,y in zip(p,b) if y<=0]
print('beta=%.2f corr=%.2f down-capture port %.2f%% vs bench %.2f%% (%dq)'%(beta, sum((x-st.mean(p))*(y-st.mean(b)) for x,y in zip(p,b))/math.sqrt(sum((x-st.mean(p))**2 for x in p)*sum((y-st.mean(b))**2 for y in b)), st.mean([x for x,_ in dn])*100, st.mean([y for _,y in dn])*100, len(dn)))
"
beta=0.70 corr=0.94 down-capture port -1.43% vs bench -4.59% (11q)
```
Regression alpha on the same series: +1.93%/quarter, t 2.97, R² 0.88 (computed the same way,
17 observations).

Cross-check on the other files used: `vi-paper-ledger.json` shows 1 refresh written as 2 same-day
periods, NAV 998,497.77 = 1,000,000 − 0.15% cost, 6 holdings, zero returns;
`vi-replay-midcap-{core80,all150,mid70}-2026-12-14.json` give +46.1%/+6.7%/−11.4% total against
+26.4%/+17.1%/+6.3% benchmarks — the §3.5 table.

---

### Source keys

| key | file |
|---|---|
| eval | docs/reports/vi-eval-2026-12-14.md |
| eval-j | docs/reports/vi-eval-2026-12-14.json |
| paper | docs/reports/vi-paper-2026-12-13.md |
| ledger | docs/reports/vi-paper-ledger.json |
| verdict | docs/reports/vi-verdict-report-2026-12-14.md |
| backtest | docs/reports/vi-backtest-2026-12-13.md |
| abl | docs/reports/vi-replay-ablation-2026-12-13.md |
| mid | docs/reports/vi-replay-midcap-{core80,all150,mid70}-2026-12-14.json |
| sector | docs/reports/vi-sector-decay-2026-12-13.md |
| div | docs/reports/vi-div-decomp-2026-12-13.md |
| flags | docs/reports/vi-flags-2026-12-13.md |
| flags-bt | docs/reports/vi-flags-backtest-2026-12-13.md |
| mom | docs/reports/vi-mom-interact-2026-12-13.md |
| us-val | docs/reports/vi-us-validation-2026-12-14.md |
| us-pap | docs/reports/vi-us-paper-2026-12-14.md |
| us-pap-j | docs/reports/vi-us-paper-ledger.json |
| us-rep | docs/reports/vi-us-replay-2026-12-13.md |
| us-ext | docs/reports/vi-us-extension-2026-12-14.md |
| etoro | docs/reports/etoro-scan-2026-12-14.md |
| us-exp | docs/reports/vi-us-expansion-research-2026-12-13.md |
| score-py | scripts/vi-score.py |
| paper-py | scripts/vi-paper.py |
| evaluate-py | scripts/vi-evaluate.py |
| jobs | docs/ssot/infrastructure/ssot.jobs.yml (`vi-paper-refresh`) |

Machine-readable numbers: `docs/reports/vi-strategy-assessment-2026-12-14.json`.
