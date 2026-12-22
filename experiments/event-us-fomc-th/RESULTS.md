# US FOMC spillover → SET: first-pass results

Catalog: `catalog/events.jsonl` — 48 FOMC decisions 2021-01 → 2026-12
(decision = day 2 of each 2-day meeting; statement 14:00 ET → next SET
session). Direction tagged via local `fred_EFFR.csv` step-change:
28 hold / 14 hike / 6 cut. Groups: banks, property, energy, etron,
consumer sector baskets; CAR = EW excess vs SET index. Plus raw SET
index CAR computed in post.

## Headline: no day-after spillover

SET index raw CAR around FOMC-next-day:

| window | hike | cut | hold |
|---|---|---|---|
| day0 | +0.16% | −0.45% | −0.16% |
| m1p1 | +0.23% | −0.67% | −0.28% |
| m5p20 | −0.60% | −1.68% | +0.36% |

All within noise (n=14/6/28). **SET does not gap or drift on FOMC days.**

Sector excess CARs day0/m1p1: all ≈ 0 — no rotation either.

## The seductive trap — long-window "cut" pattern

m5p60 excess CARs after CUT decisions: consumer −15.9%, property −7.9%,
energy −7.8% vs banks +2.5%. Looks like "Fed cuts = Thai risk-off" —
but n=6 cut events (Sep-2024, 2025-09, 2025-12, 2026-01 + 2 more), and
Fed cuts cluster exactly when Thailand was ALSO weak (2024H2-2026
bear leg). Coincident weakness, not spillover. Reject.

## Meta-finding (with BOT study)

**Thai equities 2021-2026 are insensitive to policy rates from BOTH
central banks at daily horizons** — BOT decisions ~0 CAR (206 events),
FOMC ~0 CAR (48 events). Whatever drives SET is domestic/idiosyncratic;
rate expectations are priced weeks ahead. Any real signal lives in
statement text/tone, not decisions.

## Caveats

- FOMC sample starts 2021 (calendar page covers 2021-2027); earlier
  regimes (2015-2020 zero-rate era) untested — extendable
- Cut n=6 too small for any split claim; hike n=14 marginal
- EFFR-step tagging is a proxy for decision direction (works: verified
  vs known 2022-23 hiking cycle)
- Only scheduled 2-day meetings; notation votes/emergencies excluded

## Verdict

**NULL for trading; informative for regime model.** Do not build
FOMC-day strategies. Record as prior: SET ≈ domestic-driven;
US macro enters through slower channels (trade, tourism, THB) not
daily equity CARs.
