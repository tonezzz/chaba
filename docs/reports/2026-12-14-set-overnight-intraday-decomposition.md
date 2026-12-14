# SET overnight vs intraday decomposition — all returns are overnight

2026-12-14 · follow-on to signal-horizon-screen · data: daily index
CSVs (25yr) + set_intraday 1h (2yr, cross-check) · scripts
`research/overnight_decomp.py` (1h) + inline daily decomposition

## Finding

Every SET-family index shows the same structural split, stable across
**25 years and all three decades**:

| index | days | overnight bp/day (hit) | intraday bp/day (hit) |
|---|---|---|---|
| SET | 6,571 (2000–2026) | **+10.0 (0.65)** | **−7.6 (0.47)** |
| SET50 | 5,813 (2001–2026) | +8.8 (0.61) | −5.0 (0.47) |
| SET100 | 5,114 (2005–2026) | +8.0 (0.61) | −5.8 (0.46) |
| MAI | 5,908 (2002–2026) | **+16.1 (0.73)** | **−14.1 (0.44)** |
| SETHD | 3,728 (2011–2026) | +5.2 (0.59) | −3.7 (0.47) |

Decade split (overnight / intraday cumulative): SET +2440%/−94%
(2000s), +671%/−72% (2010s), +217%/−71% (2020s) — the sign never
flips. The 1h intraday data (480 days) reproduces it independently:
SET +60% overnight vs −36% intraday cumulative.

Net effect: holding continuously earns ~+2.4bp/day (the difference);
the anomaly is *where* returns concentrate, not free money.

## Interpretation

- Classic overnight-return anomaly, unusually strong in THA equity
  beta. Plausible drivers: foreign-flow timing around the 16:30→10:00
  break, retail sentiment marking at the open auction, T+2 settlement
  dynamics.
- Explains part of why daily+ trend/momentum cells show skill on SET:
  they proxy the overnight drift, not intraday timing.
- **Intraday implication**: the session is reliably negative — any
  intraday-long structure fights the tape; any intraday-short
  structure (not accessible) would harvest it.

## Harvestability — the honest math

Capturing ONLY the overnight leg means buy-at-close / sell-at-open
daily: ~+10bp/day gross vs ~10–25bp round-trip cost (ETF/futures)
→ **edge ≈ cost, likely negative net** for retail vehicles. The
anomaly is real; monetization needs either (a) a cheaper execution
vehicle (SET50 futures basis, odd-lot, block), (b) selective
overnight-only entries on high-conviction days rather than daily,
or (c) acceptance that continuous long-hold already captures it.

## Caveats

1. **Open-print convention unverified externally** — the "open" comes
   from the same siamchart/Yahoo pipeline as closes; the 16:30→10:00
   gap is real market structure but the exact open print should be
   cross-checked against SET's official opening auction values before
   trading on it.
2. 25yr includes multiple regimes; the per-decade consistency is the
   strongest evidence, not any single year.
3. MAI's numbers are inflated by its parabolic run — direction is
   consistent, magnitude is not a forecast.

## Follow-ups

- Card `set-overnight-harvest-study`: cost-adjusted harvestability
  (futures vs ETF vs selective-entry), external open-price
  verification, and whether overnight-only conditioning improves the
  existing trend signals (e.g., enter at close only when signal+regime
  agree).
