# Industry-cluster lead-lag backtest — 2026-12-14

Card: `industry-cluster-lead-lag-backtest-does-d97b7f`
Tony directive 2026-12-14: *"how can we backtest this group so we have data
to support our theory?"* — theory = SYNTEC/CK verdict logic (commit
`4ec51f8d14e`): economically-linked SET groups move in sequence, property
developers bloom -> construction orders/earnings follow with a lag
("different pace and size").

Machine-readable data: `docs/reports/industry-linkage-2026-12-14.json`
(generator: `experiments/gold-thb-usd-causality/research/industry_linkage.py`)

## Headline answer

**At group level, the specific developer -> construction channel is dead.**
`property_dev -> construction` shows partial corr **+0.011** at lag-1 and
**negative** at lag-2/3 (-0.08/-0.11); under the strict spec (also
controlling the follower's own contemporaneous return) it goes **-0.056**.
The two groups are almost synchronous — contemporaneous corr **0.75** —
they co-move, they do not sequence.

**The broader claim gets only marginal support.** The pre-registered
discriminating test (theory-pair mean partial-corr vs volatility-matched
random pairs, both directions of theory pairs excluded from the pool,
461-pair null, 2000 draws) gives:

| horizon | theory mean pc | matched-null mean | empirical p |
|---|---|---|---|
| lag-1 | +0.077 | +0.037 | **0.071** |
| lag-2 | +0.041 | -0.012 | **0.038** |

Lag-2 (the literal "different pace" horizon) is the only borderline-
significant result, and it is driven by ~4 of 12 pairs. This is weak
evidence, not a pattern a verdict rule can stand on.

## Method (what was actually tested)

- **Data:** PIT SET50+SET100 union (~280 symbols incl. delisted), daily
  OHLCV 2005->2026-12, monthly group returns on last-trading-day month-ends
  (same machinery as `set_sector_rotation.py`, OPS-2369). SET sector codes
  re-cut into **24 economic clusters** (ENERG split oil&gas vs power,
  TRANS split airlines/infra/shipping, ICT split telecom-ops vs tech-dist,
  small sectors folded).
- **Per directed pair (L->F), horizon k=1..3 months:**
  `F_ret[t+k] ~ L_ret[t] + SET_ret[month t+k] + F_trail3m_mom[t]`
  (+ `F_ret[t]` in the strict spec). Reported: raw corr, partial corr,
  delta-R2, Newey-West t (lag=k for overlap).
- **Arithmetic baseline:** H4 mechanical expectation `own-autocorr(L) x
  contemp-corr(L,F)` reported per pair; the partial-corr controls are the
  refined version of the same arithmetic removal.
- **Multiple testing:** 483 directed pairs x lags, BH-FDR q=0.10.
- **Costs:** tradeable sign-rule (long F next month iff L_ret[t]>0),
  net of 0.15%/unit turnover, vs always-long-F.

## Verdict per theory pair

| pair (L->F) | claimed channel | pc lag1 | pc lag1 strict | pc lag2 | verdict |
|---|---|---|---|---|---|
| property_dev -> construction | launches -> construction orders (CK/STECON/SYNTEC) | +0.011 | **-0.056** | -0.080 | **DEAD** — co-move (rho=0.75), no sequence |
| property_dev -> conmat | property -> cement/materials | +0.006 | -0.054 | +0.022 | **DEAD** |
| banks -> property_dev | credit/mortgage -> transactions | +0.231 (t=2.9) | +0.109 | +0.005 | WEAK+ — survives strict at lag-1 only; reverse of Tony's direction |
| banks -> insurers | credit cycle -> insurance demand | +0.196 | +0.191 / +0.158 (lag2) | +0.161 | SUGGESTIVE — but n=82mo (insurers listed ~2019+) |
| banks -> nonbank_fin | rates/credit -> leasing/broking | +0.095 | +0.030 | -0.028 | mostly arithmetic |
| oilgas -> petrochem | crude -> downstream margins | +0.097 | +0.077 / +0.108 | +0.076 | SUGGESTIVE at lag-1/2 |
| oilgas -> airlines | jet fuel -> margins | -0.046 | -0.055 | -0.036 | **DEAD** — fuel-cost channel invisible in monthly prices |
| retail -> food_bev | POS -> brand shipments | +0.023 | +0.032 | +0.037 | **DEAD** |
| food_bev -> packaging | volume -> packaging | — | — | — | UNTESTABLE (packaging group has only 30 covered months) |
| etron -> tech_dist | components -> distribution | -0.047 | -0.075 / +0.117 | +0.084 | unstable sign — inconclusive/dead |
| transport_infra -> tourism | connectivity -> hotels | -0.018 | -0.016 / **+0.165** | +0.141 | SUGGESTIVE at **lag-2 only** — literal "different pace" |
| property_dev -> auto | housing -> car demand | +0.295 (t=3.1) | +0.243 | +0.065 | FRAGILE — n=57mo, tiny auto group |

## Reverse-direction check (all-pairs data)

Whatever sequencing exists inside the property complex points **opposite**
to the stated theory:

| pair | pc lag1 | p |
|---|---|---|
| construction -> property_dev | +0.187 | 0.019 |
| conmat -> property_dev | +0.182 | 0.0038 |
| media -> property_dev | +0.202 | 0.0031 |
| property_dev -> banks | +0.200 | 0.001 |
| property_dev -> construction | +0.011 | 0.91 |

Construction/materials/media *lead* property developers; developers lead
*banks* (the credit-profit channel, arguably). None of these reverse
pairs is a declared theory pair, so they don't count toward the
discriminating test — but they show the property's internal arrow of
timing is not "developers first, contractors second".

## All-pairs screen (BH-FDR q=0.10, 483 pairs)

- lag-1: **1** significant pair — `transport_infra -> media` (not a theory
  pair).
- lag-2: **6** significant — `airlines->telecom_ops`, `steel->banks`,
  `transport_infra->{food_bev,tech_dist,telecom_ops,tourism}`.
- Only one theory pair appears: `transport_infra -> tourism` at lag-2.
- **Caveat that matters:** `transport_infra` leads *many* unrelated
  followers at lag-2 — a group that leads everything is a factor/momentum
  artifact, not evidence of specific economic linkage. Its tourism hit
  should be read the same way until shown otherwise.

## Costs

Sign-rule net edges vs always-long-F: +0.10% to +0.88%/month gross-of-beta
timing across 11 testable pairs, t-stats 0-2.6 — best cells
(`banks->nonbank_fin` +0.39%/mo t=2.6, `oilgas->petrochem` +0.60%/mo t=2.5)
do not survive the strict spec or multiple-testing honesty, and several
"edges" are just lower-beta timing on strong-trend followers. **No pair
shows a cost-viable tradeable edge.** Group monthly vol ~7-9% vs 0.15%
cost means even pc~0.2 predictability is economically marginal.

## Earnings version (fundamental thesis) — thin, disclosed

`xlsx_panel.jsonl` income statements cover ~48 SET50-ish tickers,
2021Q4->2026Q3 (~20 quarters). Group earnings = EW mean member YoY
NP/revenue growth -> follower next-quarter return. **180 pairs tested,
n=15 quarters each.** Max |corr| = 0.64 — exactly noise level for that
multiple-testing load. Theory pairs mostly *negative*
(`banks->property_dev` -0.43, `banks->nonbank_fin` -0.41,
`property_dev->conmat` -0.33). The exact names in Tony's chain
(AMATA/QH/SIRI, CK/STECON/SYNTEC) have **no fundamentals coverage** —
the core pair cannot be tested on earnings at all. **No support for the
fundamental version; data too thin to say more.**

## Caveats

- Sector classification is a **current snapshot** — delisted names are
  mostly UNKNOWN and excluded, so group membership has a mild
  survivorship tilt (same caveat as OPS-2369).
- Small groups (auto n=57mo, insurers n=82mo, packaging n=30mo) give
  fragile estimates — flagged per pair.
- The 12 theory pairs were chosen ex-ante from input-output intuition,
  but pair *selection* is still researcher degrees of freedom; the
  aggregate matched-random test is the honest summary and it is marginal.
- This tested **group indices**. Tony's verdict logic may operate at
  **stock level** (CK vs AMATA/CPN directly) — group aggregation dilutes
  idiosyncratic linkages. A stock-level version is the natural next card.

## Bottom line for the CK.BK watch thesis

The data does **not** support "property developers lead construction
stocks" as a group-level regularity — if anything the two move together.
What little survives is scattered (banks->insurers, oil&gas->petrochem,
transport->tourism at 2-month lag) and too weak to clear costs or
multiple-testing. Recommendation: keep `verdict=watch` triggers based on
*stock-level* order/earnings evidence (SET filings, actual contract
awards) rather than group price lead-lag; the group-level version of the
theory should be treated as **not supported** unless a stock-level test
reverses this.

## Reproduce

```
cd experiments/gold-thb-usd-causality
# data lives on tony-dell exec checkout (gitignored); pull set.csv,
# set_constituents_pit.csv, set_pit_sectors.csv, set_pit_stocks/,
# xlsx_panel.jsonl into data/
.venv/bin/python research/industry_linkage.py --data data \
    --out /tmp/industry-linkage
```
