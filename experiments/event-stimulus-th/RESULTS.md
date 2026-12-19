# OPS-2695 — Thai government stimulus packages: first-pass results

Card: `docs/ssot/kanban/cards/event-study-thai-government-stimulus-sup-cdfcf0.yml`
Catalog: `catalog/events.jsonl` — 10 events, 2020-03 → 2024-11
Method: `analyze.py` — equal-weight sector baskets of PIT SET symbols, CAR vs SET
index over pre10/day0/m1p1/m5p1/m5p5/m5p20/m5p60 windows. Basket membership by
beneficiary theme: consumer(29) tourism(4) auto_ev(12) energy(49) fin(37) prop(42).

## Headline numbers

### H1 — beneficiary baskets outperform controls after stimulus news: **REJECTED**

Paired beneficiary-vs-control CAR difference (all-event mean, n=10):

| window | day0 | m5p5 | m5p20 | m5p60 |
|---|---|---|---|---|
| paired diff | +0.17% | −0.13% | **−1.05%** | −0.22% |

Beneficiary baskets *underperform* the control universe at the 1-month horizon.
Stimulus announcements do not produce detectable beneficiary-sector alpha at
basket level.

### H3 — diminishing effect over time: **directionally supported**

Beneficiary-basket m5p20 CAR vs event date: slope −0.0030%/day, corr −0.49 (n=10).

- 2020–2022 events: mixed-to-positive consumer CARs (+10.1% rao-ma-ting-kan,
  +2.9% copay round 2, +3.6% WTT phase 4)
- 2023–2024 events: uniformly negative (digital wallet payout −8.2%, stimulus
  400bn −2.9%, EV3.5 phase2 −4.4%)

Consistent with priced-in expectations + fiscal-fatigue narrative. Note the
2024 events coincide with a SET bear leg, so part of the late-sample weakness
is regime, not stimulus-specific.

### H2 — telegraphed → announcement-window-only effect: **inconclusive**

Beneficiary-basket pre10 CAR mean = −1.33% (n=23 basket-events). No positive
anticipatory drift detected; if anything beneficiaries dipped into the window
(confounded by generally weak tape around these dates). No leakage evidence
either way at basket granularity.

## Per-event consumer-basket m5p20 CAR (%)

```
STI-0001 2020-03-30 rao_ma_ting_kan          +10.1*
STI-0002 2020-12-08 copay2_wtt_welfare       −0.3
STI-0003 2021-09-13 copay_round2_40bn        +2.9
STI-0004 2022-01-24 wtt_phase4               −3.3
STI-0005 2023-04-07 digital_wallet_pledge    −1.7
STI-0006 2023-09-11 policy_statement_560bn   −1.6
STI-0007 2023-09-18 minwage_powercut         −2.9
STI-0008 2023-11-01 ev35_phase2              −1.1
STI-0009 2024-09-25 digital_wallet_payout    −8.2
STI-0010 2024-11-27 stimulus_400bn_2025      −2.9
```

## Caveats

- n=10 events; basket-level equal-weight CARs, not single-name market-model CARs
- consumer basket skews high-beta retail → underperforms in risk-off tape
  independent of stimulus news (STI-0009/0010 sit inside the 2024 drawdown)
- implementation/payout dates (STI-0009) are not clean "announcement" events —
  the market had already faded the scheme for ~1yr
- stimulus benefits accrue to *households*, not corporate earnings directly;
  second-order effects (consumption → revenue) may take quarters, beyond m5p60

## Verdict

Stimulus announcements are not a tradeable sector-rotation signal at monthly
horizons. The only durable pattern is temporal: early-COVID packages (2020–21)
coincided with beneficiary outperformance; post-2023 packages show none.
Kill criterion (<5 events) not triggered (n=10), but H1 is rejected and the
remaining hypotheses are either inconclusive (H2) or descriptive-only (H3).
