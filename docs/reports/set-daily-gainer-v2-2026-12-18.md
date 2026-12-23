# SET daily-gainer v2 — kill-or-promote realism tests — 2026-12-18

Card: `dead-cat-gainer-reversion-v2-borrow-cove-41b3bd` (OPS-2638),
follow-up to OPS-2601 (`set-daily-gainer-2026-12-15.md`).
Script: `experiments/gold-thb-usd-causality/research/set_daily_gainer_v2.py`
(reuses v1 loaders/conditioners; same `--from 2007-01-01` window
2007-01-03 → 2026-12-14, 4857 trading days, cost 0.15%/leg-turn).
JSON: `docs/reports/set-daily-gainer-v2-2026-12-18.json`.

**Verdict: REJECT.** Borrow coverage tops out at ~47% (<50% promote
bar), the borrow-constrained tradeable sim is net-negative at every
threshold, and the volume-filtered pooled basket actually destroys the
day-1 edge. Registry `set-daily-gainer-ls` → `reject`.

## Pre-registered kill criteria (from the card)

Promote to paper-ledger candidate ONLY IF **borrow coverage ≥50%** AND
**net Sharpe ≥1.0 survives entry-at-open AND uptick penalty**.

| criterion | result | pass? |
|---|---|---|
| borrow coverage ≥50% | best 46.8% (SET100-PIT, e3/pooled); e5 38.6%; SET100∩SBL ~35% | **FAIL** |
| net Sharpe ≥1.0 @ open-entry + uptick pen | borrow-masked sims: −0.10 / +0.33 / −0.87 | **FAIL** |

## 1. Borrow coverage (dead-cat cohort = mom6≤0 gainers, up-regime)

Two measures: (a) **SET100 PIT membership at event date**
(`set_constituents_pit.csv`, point-in-time — the SET's own short-sale
eligibility rule for common stocks is "SET100 constituents", so this
is the hard eligibility floor); (b) **Bualuang Securities SBL list
2026-12-04** (182 tickers, broker borrow snapshot — TTB Wealth's site
returned HTTP 503 and SET's eligible-list downloads need login; the
snapshot is NOT PIT, applied to all history = optimistic upper bound).

| event def | n events | SET100-PIT | SBL snapshot | SET100∩SBL |
|---|---|---|---|---|
| ≥+3% | 9,381 | 46.8% | 46.0% | 34.9% |
| ≥+5% | 3,580 | 38.6% | 38.8% | 27.5% |
| pooled (≥3% & vol>2×med20) | 5,310 | 46.8% | 46.6% | 34.9% |

- ~250 unique symbols per cohort; dead-cat names are systematically
  the SMALLER half of the index — SET100 membership is ~47% vs ~100%
  for the full eligible universe.
- SET100-PIT ≈ SBL-snapshot coverage (within ~1pp) — broker lists track
  the index closely; actual borrow AVAILABILITY (securities on loan)
  is a further haircut we cannot observe historically.
- e5's SET100∩SBL overlap (27.5%) is below the 30% dead-on-arrival
  line; e3/pooled sit in the 30–50% dead zone.

## 2. Entry timing (day-1 spread, up-regime, gross / net −0.30%)

| event | close-entry | next-open naive | next-open zero-plus |
|---|---|---|---|
| ≥+3% | +0.67 / +0.37 | +0.04 / **−0.26** | +0.66 / +0.36 |
| ≥+5% | +1.49 / +1.19 | +0.10 / **−0.20** | +1.56 / +1.26 |
| pooled | +0.21 / **−0.09** | +0.01 / −0.29 | +0.21 / −0.09 |

- **Naive open entry kills the edge** (net negative everywhere): the
  day-1 reversion is largely an *overnight-gap* phenomenon, and both
  legs enter after the gap. Long leg buys gapped-up continuation names
  at the open; short leg sells gapped-down dead-cat names at the open.
- **Zero-plus-compliant open entry is *better* than close-entry**
  (e5: +1.56% vs +1.49% gross): when a dead-cat name gaps below prior
  close, Thai rules forbid shorting under last price — compliant fills
  happen at the *higher* prior close when price trades back up
  (~6–8% of gap-down shorts never recover → unfilled, excluded =
  conservative). The compliant short captures more of the reversion
  than the naive open fill.
- Session check: post-2026-11-16 SET hours are ~10:00–12:30 +
  ~14:00–16:30 ICT continuous with a **pre-close auction 16:30→~16:40
  (random close)** — "signal close" entry = closing-auction fill,
  feasible but single-price/no time priority. Next-day open = morning
  pre-open auction ~09:55 or continuous from ~10:00.
- **First-hour VWAP (5m bars)**: coverage only 2026-11-16→12-17, ~106
  symbols → n≤8 long / n≤1 short events. Inconclusive; noted, not
  decision-relevant.

## 3. Uptick rule

SET rule (verified on set.or.th): shorts must be ≥ last traded price
(zero-plus, modeled mechanically above); if prior close dropped ≥10%,
next-day shorts must be strictly *above* last price.

- **Entry-day flag rates**: close-entry (ATC on signal day) 1.7–6.0%
  of short events (the day *before* the pop crashed ≥10% — common in
  this cohort); next-day-open entry **0.0%** — structurally impossible,
  since the signal day itself is a ≥+3% gainer.
- Card-literal flag (signal-day close ≥10% below prior close): **0
  events** — vacuous for gainers, as expected; the operative flag is
  the entry-day rule above.
- Penalty sensitivity @ +50bps on flagged entries: spread impact only
  ~2–9bp (e.g. e5 close 1.494→1.464%). **Uptick is NOT the killer.**

## 4. Pooled basket (≥+3% & volume > 2× trailing-20d median)

The volume filter is a *strict subset* of e3 (≥+5% ⊂ ≥+3%), so it
**thins** baskets rather than thickening them: pooled short-leg mean
1.09 names/day, 61% zero-days (vs e3: 1.93 / 55%). It also *degrades*
the edge — pooled close-entry net Sharpe **−0.17** vs e3's +1.75:
high-volume gainers carry informed flow, not speculative pops.

Daily LS sim (regime-gated, net of 0.15%/leg-turnover; v1's
close-entry numbers reproduce exactly: e3 1.75, e5 2.97 ✓):

| event | close | close+uptickpen | open-naive | open-zp | open-zp+borrow100 | +uptickpen | +SBL-snap |
|---|---|---|---|---|---|---|---|
| ≥+3% net Sharpe | 1.75 | 1.70 | −0.54 | 2.60 | **−0.10** | −0.10 | −0.82 |
| ≥+5% net Sharpe | 2.97 | 2.90 | −0.25 | 3.83 | **0.33** | 0.33 | −0.30 |
| pooled net Sharpe | −0.17 | −0.20 | −0.89 | 0.58 | **−0.87** | −0.87 | −1.24 |

(avg short basket under borrow mask: 0.26–0.83 names, 69–85% zero-days)

## Why it dies

1. **Borrow coverage ~47% max** — and that's the *optimistic* bound
   (PIT index eligibility; actual borrow availability is thinner).
   The dead-cat cohort is exactly the non-SET100 tail.
2. **The borrowable subset doesn't carry the edge**: masking shorts to
   SET100-PIT members drops net Sharpe to ~0/negative — the names that
   revert hardest are precisely the unborrowable ones (selection
   effect, not just fewer bets).
3. **Basket sizes stay tiny even pooled** (<1 short name median) —
   idiosyncratic-name noise dominates; 55–85% of days have zero shorts.
4. The naive-open result shows the edge is an overnight/gap artifact;
   the compliant-zp variant rescues the *price* but not the *borrow*.

## Caveats

- SBL list is a 2026-12-04 snapshot applied retroactively — real
  historical borrow availability was likely worse in early years.
- Unfilled-gap-downs are excluded (conservative); a real desk might
  chase with smaller size.
- All results in-sample 2007→2026-12; regime gate shares v1's
  in-sample selection bias; currently FLAT (SET mom6 < 0).
- VWAP leg is a 3-week/106-symbol window — descriptive only.

## Reproduce

```
cd experiments/gold-thb-usd-causality
python3 research/set_daily_gainer_v2.py --from 2007-01-01 \
    --out ../../docs/reports
# needs gitignored data/: set.csv, set_pit_sectors.csv,
# set_constituents_pit.csv, set_pit_stocks/, set_intraday/
# (rsync from tony-dell exec checkout); SBL token file committed at
# research/set_sbl_bualuang_2026-12-04.txt
```
