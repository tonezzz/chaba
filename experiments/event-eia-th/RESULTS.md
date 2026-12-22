# OPS-2696 — Thai EIA / environmental / industrial-estate events: first-pass results

Card: `docs/ssot/kanban/cards/event-study-thai-eia-environmental-facto-4b5dfb.yml`
Catalog: `catalog/events.jsonl` — 10 events, 2009-08 → 2017-08
Method: `analyze.py` — per-event explicit ticker groups (affected names +
sector read-across baskets), EW mean daily excess log-return vs SET index,
CAR over pre10/day0/m1p1/m5p1/m5p5/m5p20/m5p60 + 400-day seeded placebo.

## The flagship sequence — Map Ta Phut (Rayong industrial estate)

Five events around the Section-67 / EIA court battle, affected basket
= PTT, SCC, IRPC, AMATA (companies with Map Ta Phut exposure):

| event | day0 | m5p5 | m5p20 | m5p60 |
|---|---|---|---|---|
| EIA-0003 permit suspension (2009-09-29, 76 plants halted) | −0.63% | −3.67% | **−7.19%** | **−8.51%** |
| EIA-0004 reversal — 74 reopen (2010-09-02) | +1.77% | +5.21% | **+6.20%** | +3.06% |
| EIA-0005 protest (2010-09-30) | −0.89% | −2.29% | −3.83% | +2.40% |

Clean symmetric pattern: adverse ruling → persistent negative drift;
relief ruling → positive drift; renewed protest → negative drift again.
Industrial-estate basket (AMATA/WHA/IRPC/PTTGC/SCC) tracks the same shape
(−8.34% / +6.70% / −4.86% at m5p20) — the effect is complex-wide, not
company-specific. **H3 strongly supported.**

## Power-sector EIA events (private developers → sector read-across)

| event | basket | day0 | m5p5 | m5p20 | m5p60 |
|---|---|---|---|---|---|
| EIA-0007 Krabi coal EIA rejected (2015-03-06) | power | −0.13% | −1.94% | −3.34% | **−7.65%** |
| EIA-0008 TPIPL Srisakorn EIA-fail rumor (2017-02-13) | affected=TPIPL | −0.01% | +3.71% | +16.11% | −0.26% |
| EIA-0009 Khao Hin Son EHIA rejected (2017-03-24) | power | −1.00% | −0.13% | −0.76% | −0.86% |
| EIA-0010 Thepa 2200MW EHIA approved (2017-08-17) | power | −0.19% | −0.37% | +1.87% | **+9.62%** |

- **H1 supported**: permit suspension −8.5% m5p60 (persistent); power-basket
  EIA rejections negative (−3.3%, −0.8%, −7.7% m5p60 for Krabi).
- **H2 partially supported**: Thepa approval +9.6% by m5p60 — but it GREW
  into m5p60 rather than fading (n=1, private consortium, sector proxy).
- **TPIPL anomaly**: kaohoon reported −9% intraday on the EIA-fail rumor,
  but close-to-close CAR ≈ 0 day0 and +16% m5p20 — the market treated it as
  a denied rumor and rallied. Lesson: intraday headline spikes revert;
  official denials resolve fast. PIT close data cannot see the wick.

## Precursor events (EIA-0001/0002, Aug–Sep 2009)

Affected basket +14.0%/+6.3% m5p20 excess — strongly positive drift BEFORE
the adverse ruling. Post-GFC rebound + high-beta PTT/SCC likely inflated
this; excess-vs-index controls market direction but not beta. Treat as
unclean — real anticipation can't be separated from beta at n=2.

## Placebo context

Event mean m5p20 +2.09% vs placebo −0.09% (p10 −6.35% / p90 +6.87%, n=6000).
Map Ta Phut suspension (−7.19%) and reversal (+6.20%) sit at/inside the
placebo tails — individually not decisive, but the *directional consistency*
across the 3-event adverse→relief→adverse sequence is the signal.

## Caveats

- Map Ta Phut cluster = ONE prolonged episode; its 5 events are correlated,
  effective n for the cluster ≈ 1 episode + power-sector n ≈ 4
- Power-basket events have private/non-listed developers — CARs measure
  sector sentiment, not project-owner P&L
- TPIPL day0 misses intraday moves (close-to-close only)
- Pre-2011 events lack PTTGC/WHA coverage in baskets (EW adapts)

## Verdict

**Keep.** EIA/permit news moves Thai industrials measurably: the Map Ta
Phut sequence is the cleanest event-study signature in the program so far
(−8.5% persistent on suspension, +6.2% on reversal). Tradeable read:
adverse EIA/permit rulings on industrial-estate complexes → short the
complex 1-3 months; relief rulings → long. Single-name EIA rumors revert
on denial. Next stage: extend catalog (data-center EIA wave 2024-25,
Map Ta Phut II, industrial estate expansion disputes) via OSOS/GDELT harvests.
