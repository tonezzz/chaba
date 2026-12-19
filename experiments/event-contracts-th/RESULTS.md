# Results — stage 1 (2026-12-19, n=36 announcer events)

Catalog stage 1: 37 curated events from the SET news index
(`set50_factsheets/news_index_pre2023.jsonl`, coverage 2021-12→2026-12,
52 tickers). GDELT supplement for BOI promotions + pre-2022 coverage is
running in background (rate-limited; resumable).

Method: market-model CAR vs SET index (beta from [-60,-11], MIN_EST=30),
PIT prices with |r|>0.6 split screen. Placebo = per-ticker random days.

## Headline (all 36 events)

| window | announcer CAR | placebo |
|---|---|---|
| day0 | +0.29% | +0.04% |
| m5p5 | +1.60% | +0.06% |
| m5p20 | +2.70% | −0.15% |
| m5p60 | +3.70% (med +7.79%) | +0.30% |

## THE CONFOUND — GULF is 50% of events

GULF = 18/36 events; every other ticker is **negative** at m5p60:
ADVANC −3.94%, CRC −4.24%, GPSC −2.20%, PTTEP −1.86%, RATCH −1.85%.
GULF placebo check: random GULF days show m5p60 mean −0.82% but **p90
+20.5%** — its 60d CAR distribution is enormous; event CARs can't be
distinguished from ordinary GULF vol. The aggregate +3.7% is a
single-name artifact, not an event effect.

Event_type is perfectly confounded with ticker (license=ADVANC/TRUE,
bid_win=PTTEP, contract_win≈GULF) — type-level claims are not identifiable
at this n.

## Hypothesis verdicts (stage 1)

- **H1 sell-the-news fade: REJECTED.** No fade anywhere — but ex-GULF
  there's no positive pop either (≈flat/negative). bid_win (PTTEP) is the
  only type that fades (m5p5 +3.2% → m5p60 −1.9%).
- **H2 peer spillover: REJECTED.** Peers *underperform* announcer
  (diff −1.9% m5p5 → −5.9% m5p60) — announcer-specific, no read-through.
- **H3 BOI > contracts: UNTESTED** — zero BOI events in SET news index
  (BOI promotions are government announcements, not company filings);
  awaiting GDELT.
- **H4 value→|CAR|: UNTESTABLE** — headlines carry no contract values;
  would need filing-detail fetch (newsdetail endpoint) per event.

## Cells worth a second look (small n, descriptive only)

- **license day0 +1.54%** (n=3, spectrum auctions) — known pop pattern,
  consistent with auction theory.
- **contract_win m5p20 +6.11%** — entirely GULF; meaningless ex-GULF.

## Next

- GDELT supplement (running): BOI promotions 2015-2026 + mega-contract
  wins (rail/metro/EPC) outside SET50 news coverage → targets the
  pre-2022 gap and non-SET50 names (STECON/WHA/AP/BTS/BEM in PIT store).
- If GDELT stays rate-limited: card stays open with stage-1 negative
  result documented; rerun analyze.py after catalog v2 merges.
