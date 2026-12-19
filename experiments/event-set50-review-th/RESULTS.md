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

---

# v2 — announcement-date leg (2026-12-19): the runup is REAL

The missing leg is now measured. `build_ann_catalog.py` extracts the
SET announcement date from each roster PDF's `published` field
(original files only; revised/methodology-change PDFs excluded;
1-60d pre-period window guard; H1-2017 recovered via _v2 fallback) →
**24 announcement events 2015-01 → 2026-07** (`catalog/events_ann.jsonl`).
`analyze_ann.py` re-anchors the same added/dropped baskets at
announcement and adds a `runup` window = announcement → day before
effective.

## The full lifecycle (paired added − dropped, excess vs SET index)

| phase | window | paired diff | hit% |
|---|---|---|---|
| pre-announcement | pre10 | **+2.77%** | 67% |
| **announcement → effective** | **runup** | **+5.05%** | **79%** |
| announcement → +10d | m5p10 | +5.02% | 71% |
| announcement → +20d | m5p20 | +2.14% | 62% |
| post drift | m5p60 | −2.78% | 48% |

Added basket runup +1.93% (75% hit) vs dropped −3.11% (21% hit).
Effective date itself: nothing (day0 ≈ 0). Post-effective: the v1
reversal — additions give the runup back over ~3 months.

## Interpretation

The index-inclusion premium is **earned between announcement and
effective date** — exactly the window v1 hypothesized. Three phases:
anticipation drift (+2.8% paired pre-announcement — SET's momentum
criteria are public, some front-running), announcement reaction
(+5.1% paired over ~10 trading days), post-effective give-back
(−2.8% paired). Coherent mean-reversion lifecycle around a
pre-announced, rules-based event.

## Tradeable shape & caveats

- **Long added / short dropped, announcement → effective**: +5% paired
  over ~2 weeks, 79% hit — the best event-study signal since buybacks.
- Episodic: ~2 reviews/year → ~2 setups/year; baskets of 3-8 names =
  high idiosyncratic vol (per-event range huge).
- Announcement detection: roster PDFs publish ~2wk ahead on
  media.set.or.th (NOT Incapsula-walled — fetch_set_index_reviews.py
  already downloads them); a watcher could poll the constituents-list
  page or the news_index filings leg.
- Pre-drift (+2.8%) means part of the edge is anticipatable without the
  announcement — a pure momentum-into-review variant may capture some.
- n=24, surviving-tickers-only baskets; demoted names that later
  delisted are underrepresented (if anything, biases dropped-basket
  CARs UP → true paired diff likely LARGER).

## Verdict

**KEEP-grade descriptive → paper-test candidate.** The lifecycle is
now fully mapped and internally consistent (premium → plateau →
give-back). Next step if pursued: announcement-date watcher (SET
roster PDF publication poll) + live cohort tracking, same pattern as
buyback-watch.
