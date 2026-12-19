# Geopolitical risk study — Phase 1 deliverable

Card: `ops-geopolitical-risk-study` (high priority, research).
Date: 2026-12-19. Phase: **1 of 4** — taxonomy + exposure pilot +
pre-registered hypotheses. Phases 2-4 (catalog build 2015-2026,
event-study run, benchmark + wiki lesson) are dispatch-sized follow-ons.

## What landed

```
experiments/geopolitical-risk-events/
├── catalog/RUBRIC-GEO.md      event taxonomy v1 — 6 types, schema,
│                              inclusion rules, source hierarchy
├── exposure-pilot.yaml        matrix schema + 5-company hand-map
│                              (PTT, AOT, CPALL, DELTA, TSLA)
└── HYPOTHESES.md              H1-H7 pre-registered with kill criteria
```

## Design decisions worth noting

- **Reuses the tech-shock machinery wholesale** — same market-model
  CAR engine, same window set, same placebo/random-pair controls.
  The new work is the *event taxonomy* and the *exposure matrix*, not
  a new statistics stack. `event_study.py` needs one extension: SET
  tickers (^SET.BK market model) alongside US/SPY.
- **Anticipation is baked into the rubric**, not bolted on: severity
  assignment, `surprise` flagging, and the mandatory pre10 window all
  derive from the fact that wars/sanctions are telegraphed. The
  tech-shock study could treat day-0 as primary; here pre10 is primary.
- **H1 is the load-bearing hypothesis**: if the exposure matrix can't
  predict which names move on events, Parts 2-4 are decoration. It's
  explicitly gated — formal test waits for >=30 mapped names; the
  5-name pilot validates the *schema*, not the theory.
- **H6 is the honest-null candidate**: tech-shock precedent says SET
  transmission to US news is weak. If geopolitical events show the
  same, the finding is "these signals don't belong in the SET book" —
  reported as a result, not a failure.
- **Multiple-testing is priced in up front**: 7 hypotheses × ~6
  windows ≈ 42 cells → DSR-style deflated bar, per the ~1,119-trial
  registry discipline. Geopolitical event studies are a data-mining
  surface; the battery pre-commits the bar before data exists.

## Pilot exposure map — honest caveats

The 5-company map (PTT/AOT/CPALL domestic-TH; DELTA export-electronics;
TSLA China+tariff-sensitive) is **order-of-magnitude estimates from
memory of latest reports** — every field carries `conf:
pilot-estimate` and a `src` pointer. Phase 1b must verify each against
the cited annual report/10-K before any score feeds a test. A wrong
exposure map invalidates H1 *silently* — this is the highest-risk
input in the study.

Early read of the pilot: DELTA and TSLA are the H3/H2 candidates
(direct tariff/sanctions channels); AOT is the H4 tourism-channel
probe; PTT tests the sovereign-stress/state-linkage channel; CPALL is
the near-zero control.

## Phase 2 spec (for the dispatch card)

- Catalog build 2015-2026, target 100+ events, GDELT primary + ACLED
  conflict + OFAC/BIS diffs + gazette notices per RUBRIC-GEO source
  hierarchy. JSONL append-mostly, quarterly source reviews.
- Exposure matrix scale-up: >=30 names (SET sectors + US comparators),
  verified against annual reports — the pilot YAML is the schema.
- Reuse `fetch_prices.py` pattern; SET price source needs a decision
  (yfinance .BK vs local candle store — check what sector-mom12 ledger
  uses).

## Open questions for Tony (non-blocking)

1. Severity-3 events are rare (~5-10 in 11y) — keep severity in the
   schema for weighting, or collapse to binary? (Recommendation: keep
   1-3, use as weight not filter.)
2. Thai-name event study needs SET daily prices back to 2015 — does a
   local candle store already cover that, or is yfinance .BK the
   source? Affects Phase 2 fetch design.
