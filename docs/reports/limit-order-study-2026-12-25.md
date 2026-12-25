# Limit-order placement study — SET candidates (2026-12-25)

**Card:** OPS-3339 · **Method:** for each name-day close, place limit at close×(1±k); fill if daily high/low touches within 5 sessions, else exit at day-5 close. Edge = vs immediate execution at signal close. Universe: 55 names (SET50 screen + VI book names), 500d window, 27,170 obs.

## Aggregate frontier (all names)

| offset | fill≤5d | med wait | mean edge | median edge | win% |
|---|---|---|---|---|---|
| SELL +0.5% | 87% | 1d | −11.8bp | +50bp | 87% |
| SELL +1.0% | 75% | 1d | −11.5bp | +100bp | 76% |
| SELL +1.5% | 67% | 1d | −2.6bp | +150bp | 70% |
| SELL +2.0% | 57% | 2d | −3.9bp | +200bp | 62% |
| SELL +3.0% | 42% | 2d | −2.1bp | +84bp | 55% |
| BUY −0.5% | 86% | 1d | −22.9bp | +50bp | 86% |
| BUY −1.0% | 74% | 1d | −22.6bp | +100bp | 76% |
| BUY −1.5% | 66% | 1d | −15.3bp | +150bp | 69% |
| BUY −2.0% | 56% | 2d | −18.8bp | +200bp | 62% |
| BUY −3.0% | 41% | 2d | −17.7bp | +82bp | 55% |

**Read:** limit orders are NOT free — unfilled tails exit 5d later and drift costs ~2-23bp mean vs market. But deeper offsets are mildly BETTER in expectation (sell +3% ≈ breakeven, buy −3% least-bad) while filling half as often. Sweet spot ≈ ±1.5-2%: near-breakeven expectation with 56-67% fill.

## Per-name fill≤5d for live orders (2026-12-25)

| order | offset | fill≤5d | med wait |
|---|---|---|---|
| BANPU ask 12.15 | +0.4% | 90% | 1d |
| BANPU ask 12.25 | +1.2% | **73%** | 1d |
| BANPU ask +2% | +2.0% | 57% | 2d |
| OSP bid 20.00 | −1.7% | 65% | 1d |
| OSP bid 19.75 | −2.9% | 45% | 2d |
| OSP bid 19.00 | −6.6% | 14% | 3d |
| CBG bid 64.00 | −2.3% | 62% | 2d |
| CBG bid 63.50 | −3.0% | 49% | 2d |
| CBG bid 61.00 | −6.9% | 19% | 3d |
| KCE bid −3% | −3.0% | 58% | 2d |
| EGCO bid −3% | −3.0% | 29% | 3d |
| GPSC bid −3% | −3.0% | 55% | 2d |
| KTB bid −3% | −3.0% | 22% | 3d |
| SCB bid −3% | −3.0% | 14% | 3d |

## Recommendations

1. **Banks need tighter bids** — KTB/SCB only fill 14-22% at −3%; use −1.5% (~55-65% fill) for bank entries.
2. **Radar −3% rung is too deep for low-vol names** (banks, EGCO, PTTGC); −1.5% is the better default; keep −3% for high-vol names (KCE, GPSC, OSP).
3. **Tony's live orders are well-placed**: BANPU 12.25 (73%/5d) fine; OSP 20.00 (65%) good; OSP 19.00/CBG 61.00 deep rungs are lottery tickets (14-19%) — acceptable as third tranche only.
4. **Caveats:** daily high/low touch ≠ guaranteed queue fill (optimistic by ~queue position); no intraday path modeling; zone/regime conditioning not split (v2).
