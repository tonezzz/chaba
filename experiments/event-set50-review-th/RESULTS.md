# SET50 semi-annual index reviews — first-pass results

Catalog: `catalog/events.jsonl` — 43 review events 2005-07 → 2026-07,
built from `set_index_reviews/rosters.jsonl` (official SET roster
snapshots, 55 periods). Groups: `added`/`dropped` baskets of PIT-covered
constituents (158 added / 145 dropped members total). Effective date =
first SET trading day of review period (Jan/Jul). CAR = EW excess vs
SET index.

## Headline: post-inclusion REVERSAL, not premium

| window | added basket | dropped basket |
|---|---|---|
| day0 | +0.01% | +0.24% |
| m1p1 | +0.57% | +0.17% |
| m5p5 | −0.17% | −0.59% |
| m5p20 | **−2.19%** | **+1.93%** |
| m5p60 | −3.55% | +0.12% |

Paired added-minus-dropped m5p20: **−4.25% (n=40)** — large and persistent.

No effective-date pop for additions (day0 ≈ 0). Instead: stocks ADDED
to SET50 fade ~2-4% over the following month while DEMOTED stocks
stabilize/bounce. Interpretation: SET selects recent winners
(momentum-based review criteria) → additions are already-extended names
that mean-revert; demotions are distressed names whose bad news is
already out → relief bounce. The index-inclusion "premium" (if any)
is earned in the pre-announcement run-up, NOT at effective date.

## Notable cells

- Worst added-basket reviews: 2024-01 (−33%), 2026-01 (−24%),
  2016-01 (−20%), 2025-01 (−20%) — January reviews coincide with
  small-cap/late-year froth unwinding
- Best dropped-basket: 2020-07 (+65%), 2009-07 (+33%) — post-crisis
  recoveries where demoted names were deeply oversold

## Caveats

- EFFECTIVE-date CARs only — the announcement-date run-up (~2wk prior)
  is not measured; needs SET announcement harvest for full picture
- Basket = 3-8 names/review → huge idiosyncratic vol (range −33%..+12%);
  the −4.25% paired mean is the signal, individual reviews are noise
- Survivorship: only currently-listed PIT tickers counted; demoted
  names that later delisted are underrepresented
- Reviews are semi-annual; ~43 events over 21yrs

## Verdict

**Descriptive-grade, tradeable-shaped.** If verified at announcement
dates, the strategy is: fade SET50 additions / accumulate demotions
around review effective dates. Cheap next step: harvest SET review
announcement dates (news index covers 2021+; older needs SET archive).
