# VI-TH PIT book — sector-filtered variants (2026-12-25)

Same PIT universe, score dates, window, TR price frame, book rule and costs as `vi-th-pit-book-tr-2026-12-15.json` (pit leg only). Candidate sets per score date are filtered by sector; the rank scorer is re-ranked within each filtered set. Bench = EW of the variant's scored universe (same convention as the base sim).

## Sector coverage (union of PIT candidates)

- symbols: 147, unresolved: 4
- sources: {'decay-smap': 84, 'yahoo-live': 52, 'energ-hand': 2, 'set-crosswalk': 5, 'set-unknown': 4}

| sector | names |
|---|---|
| Industrials | 21 |
| Financial Services | 21 |
| Consumer Defensive | 18 |
| Consumer Cyclical | 16 |
| Utilities | 14 |
| Communication Services | 11 |
| Real Estate | 11 |
| Basic Materials | 9 |
| Technology | 8 |
| Healthcare | 7 |
| Energy | 7 |
| ?unresolved | 4 |

## Results (gate=60, MOS=0.77, COST_RT=0.4%)

| variant | scorer | total | bench | excess | CAGR | Sharpe | maxDD | turnover | q-hit% |
|---|---|---|---|---|---|---|---|---|---|
| ex-bottom3:rank | +4.7% | -4.8% | +9.5% | +1.0% | 0.15 | -37.6% | 32% | 56% |
| ex-bottom3:v1abs | +11.3% | -4.8% | +16.1% | +2.4% | 0.23 | -41.7% | 39% | 67% |
| ex-cc-re:rank | +13.0% | -7.4% | +20.4% | +2.8% | 0.26 | -32.1% | 31% | 61% |
| ex-cc-re:v1abs | +12.6% | -7.4% | +20.0% | +2.7% | 0.24 | -48.3% | 35% | 72% |
| live:rank | +36.1% | -10.6% | +46.7% | +7.2% | 0.47 | -26.9% | 46% | 61% |
| live:v1abs | -0.2% | -10.6% | +10.4% | -0.0% | 0.09 | -47.2% | 34% | 72% |

## Delta vs live book (same scorer)

| variant:scorer | Δtotal pp | Δexcess(own bench) pp | excess vs LIVE bench pp | Δvs live excess pp |
|---|---|---|---|---|
| ex-bottom3:rank | -31.46 | -37.21 | 15.26 | -31.46 |
| ex-bottom3:v1abs | 11.50 | 5.74 | 21.90 | 11.50 |
| ex-cc-re:rank | -23.13 | -26.31 | 23.59 | -23.13 |
| ex-cc-re:v1abs | 12.82 | 9.63 | 23.23 | 12.82 |

## Artifact reproduction check (live leg vs published)

| scorer | artifact total | rerun total | artifact excess | rerun excess |
|---|---|---|---|---|
| rank | +36.4% | +36.1% | +47.0% | +46.7% |
| v1abs | -0.2% | -0.2% | +10.4% | +10.4% |

## Pick sector mix (all rebalances)

| variant:scorer | sector mix | unresolved picks |
|---|---|---|
| ex-bottom3:rank | Financial Services:61, Healthcare:55, Consumer Defensive:36, Energy:29, Industrials:23, Basic Materials:22, Technology:7, Communication Services:2 | 0 |
| ex-bottom3:v1abs | Energy:41, Industrials:29, Financial Services:29, Healthcare:17, Basic Materials:15, Consumer Defensive:15, Communication Services:5, Technology:2 | 0 |
| ex-cc-re:rank | Financial Services:64, Healthcare:45, Consumer Defensive:37, Energy:31, Basic Materials:28, Industrials:23, Technology:7, Utilities:2 | 0 |
| ex-cc-re:v1abs | Energy:40, Financial Services:33, Industrials:28, Basic Materials:17, Healthcare:14, Consumer Defensive:12, Utilities:8, Communication Services:4 | 0 |
| live:rank | Financial Services:47, Real Estate:28, Energy:24, Basic Materials:23, Industrials:23, Healthcare:22, Consumer Defensive:22, Consumer Cyclical:10 | 0 |
| live:v1abs | Energy:40, Real Estate:38, Financial Services:34, Industrials:28, Basic Materials:17, Healthcare:14, Consumer Defensive:12, Utilities:8 | 0 |

## Read

**Reproduction:** the live leg re-ran the published artifact to <0.001pp on v1abs total return; rank drifted −0.3pp (six delisted names lack Yahoo bar caches in this worktree → PIT-close fallback moved a few metrics). Treat rank deltas <~0.5pp as noise.

**v1abs (the live book rule): sector exclusion wins.** Dropping Consumer Cyclical + Real Estate lifts total return −0.2% → +12.6% (**+12.8pp**), own-bench excess +10.4% → +20.0% (**+9.6pp**), Sharpe 0.09 → 0.24, and vs the *live* bench the filtered book makes +23.2pp excess. The gain is broad, not one quarter: better in 2023/2025/2026, roughly flat 2022, slightly worse 2024. Real Estate was the real drag — it took 38 of ~200 v1abs pick-slots (the book was never really "consumer cyclical"; CC only took 4). Adding Utilities to the exclusion (ex-bottom3) gives back ~1.3pp — utility names were net contributors, so **the card's named pair (CC+RE), not bottom-3-rho, is the right cut**.

**rank scorer: exclusion loses badly.** ex-cc-re:rank −23.1pp total, ex-bottom3:rank −31.5pp vs live:rank. Under percentile-rank semantics the excluded sectors held the big recent winners (property/consumer rally 2025-26), and filtering also thins the gated pool (gate rule count 12→6, top-quintile fallback 6→12 = less selective). Sector exclusion is a v1abs-specific fix, NOT a universal book improvement — consistent with the decay study where the *absolute* value/IV gates failed in those sectors while rank ordering still found winners there.

**Caveats:** one 4.5y PIT window, one market regime; sector labels are today's classification (slow-moving, minor lookahead — same caveat as the decay study); 4/147 union names unresolved (kept, never picked anyway — 0 unresolved picks); ENERG names without Yahoo coverage were split Utilities/Energy by name heuristic + hand map (8 delisted names, listed in script).

**Proposal — rebalance rule for vi-paper selector:** add a `sector_exclude` option to `SHADOW_VARIANTS` (alongside `sector_cap`) = {"Consumer Cyclical", "Real Estate"} on the v1 scorer — e.g. variant `v1-exccre`. It should race mark-only like the other shadows; do NOT wire it as a gate on the live book from this evidence alone (single PIT window + the rank-scorer reversal argue for forward shadow evidence first). Two blockers found while wiring this: (1) `vi-paper.fetch_sectors` reads `modules=quoteType`, which no longer returns sector/industry → `data/vi-paper/sectors.json` has been all-None since at least 2026-12-15, so every `sector_cap` shadow variant has been a silent no-op (unknown sector → unique bucket → cap never binds); the fix is `modules=assetProfile`. (2) Sector exclusion needs the same sector source — resolve via assetProfile once (1) lands, with `set_pit_sectors.csv` crosswalk as documented fallback for names Yahoo doesn't cover.
