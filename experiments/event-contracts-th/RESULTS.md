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

---

# Catalog v2 — BOI approvals as sector-basket events (2026-12-19)

GDELT leg was killed (hours of 429 backoff, 0 articles). Replaced by the
OSOS E-NEWS enum: ids 1100-2500 fully harvested on tony-dell → 1,127
articles → `extract_boi_events.py` → 48 approval candidates
(`~/gold-eval/forecast/event_contracts/boi_candidates.jsonl`).

Ticker-level mapping yielded only ~3 usable names (BOI approvals are
sector-level government news, not company filings) → redesigned as
**sector-basket events**: `build_boi_catalog_v2.py` hand-maps 18
project-level approvals to official SET sector codes
(`set_pit_sectors.csv`), beneficiary basket vs all-other-universe
control basket; 29 aggregate-stat/policy releases recorded with empty
groups (audit trail, no CAR). `BOI-1785` dropped as exact dup of 1783.

## Results (analyze_boi.py, n=18 events, 2021-04 → 2026-07)

Paired beneficiary − control excess CAR:

| window | mean | median | hit% |
|---|---|---|---|
| day0 | −0.22% | −0.36% | 28% |
| m5p20 | +0.05% | −0.36% | 44% |
| m5p60 | +0.82% | +0.85% | 56% |

Beneficiary-vs-index CAR: negative at most windows (m5p20 −1.14%,
m5p60 −1.59% mean; medians positive — mean dragged by two consumer
crashes: BOI2-2269 Homa −36.5% and BOI2-2084 Haier −19.8% m5p60, both
CONS names hit by 2025 tariff/trade-war selling, not BOI effects).
Placebo context: event m5p20 mean −1.22% inside placebo p10/p90
(−5.91/+5.42) — pure noise.

## H3 verdict: REJECTED at sector level too

BOI project approvals do **not** produce beneficiary-sector excess
returns at any horizon. Combined with stage-1 (contract wins = GULF
artifact, no fade, peers underperform), OPS-2697 closes:

- contract/BOI announcement headlines carry **no tradeable signal**
- the only contract-study survivor remains descriptive: spectrum
  license day0 pop (n=3) — too thin to act on

Note: OSOS E-NEWS now flows continuously into the news_candidates pool
via the `primary-source-boi` job (15m cadence) — future BOI approvals
are captured automatically if a catalyst ever emerges.
