# Anomaly-survivor validation — OPS-1743-style gauntlet

**Date:** 2026-12-19 · **Card:** `lab-anomaly-survivor-validation`
**Parent:** `lab-anomaly-sweep` (OPS-2656) —
`docs/reports/anomaly-sweep-2026-12-19.md`
**Pre-registration:** `research/anomaly_survivor_validation.yml`
(committed `ab98b98` **before** scoring)
**Script:** `experiments/fdi-sector-impact/research/anomaly_survivor_gauntlet.py`
**Machine output:** `experiments/fdi-sector-impact/data/anomaly_survivor_gauntlet.json`
(+ `gauntlet_h3_{SET,SET50}_windows.csv`; gitignored lab data)
**Engine:** `anomaly_sweep.py` loaders + `microstructure_factor_study.py`
share-count sim + `lowvol_implementability.py` masking — all imported
verbatim (OPS-1743 conventions: cost_side/side, 63d-median turnover
floors, fixed top-K concentration, OPS-0133 eras).

## Scorecard

| survivor | G1 beta | G2 liq floor | G3 net-of-cost | G4 capacity | G5 concentration | G6 era | verdict |
|---|---|---|---|---|---|---|---|
| H1a 5d reversal | PASS (98% ret.) | **FAIL** | **FAIL** | FAIL | n/a (neg ref) | **FAIL** | **KILL** |
| H1b 21d momentum | PASS (76%) | WEAK | WEAK | PASS | PASS (130%) | PASS | **MONITOR** |
| H2 52w-high | PASS (97%) | PASS (barely) | PASS | PASS | PASS (97%) | PASS | **PROMOTE-TO-PAPER** |
| H3 turn-of-month | sign ok | n/a | PASS@mid | vehicle ok | n/a | PASS (decaying) | **MONITOR** |
| H4 day-of-week | sign flip on overlay | n/a | FAIL | n/a | n/a | — | **KILL** |
| H9 SPX→SET | n/a | n/a | FAIL | n/a | n/a | PASS (rel.) | **KILL** (as strategy) |
| H10 XAU January | n/a | n/a | PASS | n/a | n/a | **WEAK** (pre-2011 neg) | **MONITOR** |

Multiple-testing note (pre-registered): gates are robustness checks on
already-selected survivors — the family-wise selection risk lived in the
sweep's 12-hypothesis screen (Bonferroni-noted there). This gauntlet can
only downgrade. 6 survivors × ≤6 gates ≈ 30 evaluations, correlated.

---

## H1a — 5-day reversal → **KILL**

The sweep's flagship does not survive implementation.

- **G1 beta PASS:** decile spread +0.85%/5d raw → +0.83% residual
  (98% retention), both era halves positive, t=3.44. The reversal is
  NOT a beta artifact (loser-decile β 1.06 vs winner 0.99 — mild tilt
  only). The anomaly is real; it is unharvestable.
- **Portfolio sim (weekly step-5, horizon-matched):** excess vs SET
  **−370.8pp** over 24.6y; all three OPS eras negative
  (−221/−84/−62pp). Gross edge (+0.19%/5d naive ≈ +19%/yr) is eaten by
  **turnover = 1.77 per rebalance** (~89% of the book changes hands
  weekly → ~31%/yr cost at base 0.35%/side, ~66%/yr at 1.5% RT).
- **G2 FAIL:** floored variants on the primary schedule are negative at
  BOTH floors (10M: −242pp; 50M: −60pp). Only liq50m+monthend is barely
  positive (+9.5pp) — diluted horizon, not a rescue.
- **G3 FAIL:** excess negative at every cost level incl. the cheapest
  (0.25%/side: −296pp).
- **G4 FAIL:** pick turnover p10 = 0.53M THB/day; at NAV=1M THB
  participation at p10 = 9.0% (borderline), 5M → 44.9%, 10M → 89.9%.
- **G5:** reference is negative — curve meaningless; footnote: fixed
  top-5 of the same score = **+302pp** (extreme-tail bounce exists but
  is 5 names wide, capacity ~nil, likely frozen-name artifact).
- **G6 FAIL:** 0/3 eras positive.

**Why it died:** the 5d reversal is a genuine microstructure premium,
but monetizing it requires ~weekly full-decile turnover. At SET retail
costs (0.35–0.75%/side) the ~19%/yr gross cannot carry ~31–66%/yr
friction. Only a much cheaper execution stack (institutional DMA,
intraday crosses) could harvest it — out of scope for a ~1M THB book.

## H1b — 21d momentum → **MONITOR**

Same family as H2 but the weaker expression.

- **G1 PASS:** raw +0.86%/21d → residual +0.66% (76% retention), both
  eras +, t=1.52 (thin).
- **Primary (step-21):** +1963pp excess, strat CAGR 13.65% vs bench
  ~5.4%, Sharpe 0.66 vs 0.37; eras +446/+147/+21pp — **monotonic era
  decay**, E3 barely positive.
- **G2 WEAK:** survives 10M floor (+620pp, n=14) but **fails 50M**
  (−12.8pp, n=12).
- **G3 WEAK:** +3373/+1963/+784/**−0.36**pp at 0.25/0.35/0.50/0.75%
  side — dies exactly at the 1.5% RT stress.
- **G4 PASS:** p10 0.87M THB/day; participation 5.5%/27.4%/54.9% at
  1/5/10M THB.
- **G5 PASS:** top-20 retains 130% of reference.
- **G6 PASS:** 3/3 eras positive (though decaying).

Verdict MONITOR: real but fragile — needs sub-50M names, dies at stress
cost, and the era trend says the premium is thinning. H2 is the same
phenomenon measured better; H1b adds nothing on top.

## H2 — 52-week-high momentum → **PROMOTE-TO-PAPER**

The cleanest survivor — George-Hwang confirmed *and* implementable.

- **G1 PASS — and the beta story inverts:** raw spread +2.83%/21d →
  residual +2.76% (97% retention), eras +3.24/+2.27%, t=5.72. Decile
  betas: near-high (winner) decile **β=0.73** vs far decile **β=1.20** —
  the momentum premium is carried by LOW-beta names; beta-neutralizing
  barely touches it. This is the opposite of the H1a tilt.
- **Primary (month-end top-decile, ~21 names):** excess vs SET
  **+12,802pp** over 23.7y; strat CAGR **22.9%** vs bench ~5.5%,
  Sharpe **1.31** vs 0.42, maxDD −48.6% vs bench worse; eras
  +1196/+302/+105pp — all positive, decaying but alive.
- **G2 PASS (barely):** 10M floor +1999pp (n=14); **50M floor +24pp**
  (n=12) — positive but ~zero; at 1.5% RT the floored variant is +0.01pp.
  Honest read: the unfloored basket's huge excess lives disproportionately
  in sub-50M THB/day names; the ≥50M expression retains ~nothing.
- **G3 PASS:** +17,682/+12,802/+7,832/**+3,340**pp at
  0.25/0.35/0.50/0.75% side — survives even 1.5% RT on the unfloored book.
- **G4 PASS:** pick turnover p10 0.89M, p50 38.2M THB/day; participation
  5.4%/26.8%/53.6% at 1/5/10M THB — no bind at book scale.
- **G5 PASS:** top-20 retains **97%** of reference (12,401 vs 12,802pp);
  top-5 +9,675pp — the premium is broad *and* concentrated-safe, the
  rare combo (contrast lowvol's 32%-at-top-20 failure).
- **G6 PASS:** 3/3 eras positive.
- Turnover 1.10/rebalance monthly (~4.6%/yr cost at base) — cheap for
  what it earns.

**Caveats for the paper spec:** (a) the +12,802pp is an unfloored-basket
number — the realistic expression is the 10M-floored variant (+1,999pp,
~14 names) or an explicitly-accepted thin-name basket; (b) era decay is
real (E3 +105pp ≈ +4pp/yr) — momentum crashes are the known failure
mode; (c) 22.9% CAGR will not survive contact with real spreads on the
thin tail — the paper ledger is the arbiter, exactly like lowvol.

## H3 — turn-of-month → **MONITOR**

- Replication on the tradeable window (buy close before window, sell at
  window end — earns exactly the 4 session returns): SET **+0.497%**
  simple/window (log +0.445%, t=3.47, hit 55.4%, n=619 months 1975+);
  **SET50 +0.610%** (t=3.39, hit 58.3%, n=288, 2001+) — the vehicle
  window is *stronger* than the index. Eras both positive on SET
  (+0.39/+0.60%); SET50 decays (+1.07% → +0.15%).
- **I2 net:** ~12 switches/yr. At 0.10% RT/switch → +4.8%/yr (SET),
  +6.1%/yr (SET50); at 0.25% → +3.0%/+4.3%; at 0.50% → ~0%/+1.3%.
- **The honest catch:** TOM-only is invested ~19% of days. Gross
  ~+6–7%/yr on committed capital vs SET50 buy-and-hold ~+9.2%/yr —
  **it underperforms just holding the index**, even before costs.
  Its value is as an execution-timing overlay (shift entries/rebalances
  into the window), not a standalone strategy — matching the sweep's
  own framing. Vehicle exists (TDEX=SET50 ETF, futures, unit trusts);
  capacity non-binding at book scale.

## H4 — day-of-week → **KILL** (as strategy and as overlay)

- Standalone weekday rotations die on costs: fri_only / thu_fri /
  avoid_mon are gross-positive (fri_only +8.7%/yr, avoid_mon +12.5%/yr
  gross) but at ≥0.10%/side (~52 switches/yr ≈ 10–15%/yr friction)
  every variant goes negative (−60% to −97% total).
- **Overlay — wrong-signed:** on month-end rebalance entries, day-1 is
  a Monday 37.5% of the time, and post-month-end Mondays earn **+16bp**
  (TOM dominates the unconditional −13.6bp Monday effect). Delaying
  Monday entries would cost **−0.73%/yr**, not gain. The unconditional
  weekday asymmetry does not transfer to the days a real strategy
  actually trades.
- The raw effect (Mon −13.6bp / Fri +16.4bp, p=0.0005) remains a real
  market microstructure fact — useful only inside execution-cost
  models, not as a timing signal.

## H9 — SPX→SET lead-lag → **KILL** (as tradable overlay)

- Causal version (trade at SET open on prior-SPX-session signal, earn
  open→close only): conditioning DOES improve vs always-intraday
  (+51/+120/+99pp over 12.7y for sign1d/sign5d/deadband5d, both era
  halves positive) — the correlation is real and directional.
- **But** SET's return is an overnight premium: always-intraday
  close-to-close = −210% total vs +13.8% close-to-close. Every
  conditioned rule still loses absolutely (−90% to −159% total,
  Sharpe −0.9 to −1.6) and goes further negative at any realistic
  per-side cost (125/51/33 switches per yr).
- Non-causal reference (full close-to-close conditioned, impossible to
  execute): +265% vs +13.8% — confirms the signal exists but the
  harvestable window (open→close) is the wrong slice of the day.
- Residual value: SPX direction remains a valid *sentiment/risk input*
  (consistent with the bovespa-overlay register entry's "overlay-grade"
  verdict) — not a strategy.

## H10 — XAU January → **MONITOR** (weakened on long history)

- **Spliced 1991+ series** (`xau_usd_spliced.csv`, perth_mint→GC=F,
  documented splice; n=426 months ≈ 34 Januaries vs sweep's 15):
  Jan-vs-rest diff **+1.49%/mo** (t=1.8, p_t=0.075, p_placebo=0.035,
  hit 57%) — real but roughly HALF the 2011+ estimate (+3.80%/mo,
  p=0.003). Era halves +0.53/+2.37%; **pre-2011 diff −2.3%/mo
  (negative), post-2011 +3.5%/mo** — the effect is concentrated in the
  post-2011 (ETF/ZIRP/bull) era.
- XAU-THB (1991+): +1.18%/mo, p=0.21 n.s. — THB leg dilutes it.
- XAU−DXY (2011+): +3.02%/mo, p_placebo=0.026 — survives dollar
  adjustment on the short span.
- I5 requires both subsamples positive → **WEAK** → MONITOR. The parked
  `seasonal` register entry's 2027-12 deep re-test stands, now with the
  era-concentration caveat attached.

### What it means for the gold book (51 BG, cost ~$2,084/BG)

The January effect, if it repeats at the *recent-era* magnitude
(+3.5%/mo), is worth roughly **+฿2,100–2,300/BG ≈ +฿110–120k** on the
51 BG book — meaningful vs the −฿390k hole but not thesis-changing; at
the full-history magnitude (+1.5%) it's ~+฿45k. Direction is favorable
and January is ~2 weeks out, but the pre-2011 null says this is a
recent-regime effect, not a law — worth a watch-note in the January
window, not a position change. (Book context:
`docs/reports/gold-book-recovery-2026-12-19.md`.)

## Follow-ups filed

- **PROMOTE → paper card** `lab-set-52w-high-paper` (created via
  board-api): forward mark-only paper of the near52w top-decile
  momentum basket, 10M-liquidity-floored variant alongside unfloored,
  same conventions as `set_lowvol_paper.py`.
- **MONITOR** survivors (H1b, H3, H10) recorded in
  `docs/ssot/idea-register.yml` findings; kills (H1a, H4, H9) recorded
  verdict-dead so they aren't retried blind.

## Caveats

- Portfolio sims start 2003-03 (first month/step with ≥100 eligible
  names); sort-level G1 stats run the full sweep sample (1990+).
- sim convention notes: TRW = scrubbed tr_close ffilled (suspension =
  frozen, delist = dropped next rebalance); cost = cost_side×Σ|Δw|;
  benchmarks = SET price index (sweep convention) — dividend drag on
  the benchmark slightly *flatters* the stock basket, conservative.
- H9 intraday capture assumes execution at SET open; the overnight
  premium argument is structural (verified: cc +13.8% vs oc −210.6%).
- H10 splice quality documented in `xau_usd_spliced.meta.json`
  (overlap basis −0.3%, splice-day ret −0.2%).
