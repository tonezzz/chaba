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

> **2026-12-14 update:** the pattern is historical — see
> "Harvestability" below. The edge decayed through 2025–2026 and
> flipped on the tradable ETF; treat the table as regime history,
> not a live signal.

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

## Harvestability — OPS-2442 study verdict: MONITOR-ONLY

Overnight-capture backtest (buy close → sell open daily, net of
round-trip cost), run 2026-12-14:

| index | gross bp/d | @5bp cost CAGR | @10bp | @15bp | @25bp | since-2024 @15bp |
|---|---|---|---|---|---|---|
| SET50 | +8.8 | +8.3% | −3.5% | −14.0% | −31.7% | **−52% cum** |
| SET | +10.0 | +12.4% | −0.5% | −11.9% | −31.0% | −49% cum |
| MAI | +16.1 | +30.8% | +15.8% | +2.5% | −19.6% | −44% cum |
| TDEX.BK (ETF) | +6.7 | +3.3% | −8.3% | −18.6% | −35.9% | −56% cum |

Even at an unrealistically cheap 5bp round-trip the strategy
underperforms buy-and-hold with worse drawdowns (−33 to −37%).

### The anomaly is decaying — verified on the tradable instrument

Rolling-252d mean overnight edge (bp/day):

| window-end | SET50 idx on/oc | MAI idx on/oc | TDEX.BK on/oc |
|---|---|---|---|
| 2024-12-31 | +3.0 / −1.6 | +13.8 / −23.7 | +9.5 / −11.8 |
| 2025-12-31 | +6.3 / −8.0 | +4.1 / −17.8 | +3.2 / −5.6 |
| 2026-12-11 | +6.6 / **+1.0** | +3.1 / −4.5 | **−1.3 / +9.0** |

- Index intraday leg turned **positive** in 2026 (SET50 oc +1.0bp,
  SET oc −1.7bp vs −8bp regime earlier).
- **TDEX.BK flipped completely in 2026**: overnight −1.3bp, intraday
  +9.0bp — the anomaly is already gone on the instrument you'd
  actually trade.
- MAI's edge compressed ~77% from its 2024 peak (+13.8 → +3.1bp).

Classic anomaly decay: published effect → flows arbitrage it away.
25yr of significance does not protect the next 25bp of cost.

### Residual: 1-day momentum (corrected analysis)

An apparent "prev-day conditioning" effect was re-tested correctly
(prev-day sign → next-day total return): modest continuation survives
— SET50 +6.0bp/d, SET +5.9bp/d, MAI +13.6bp/d, TDEX +3.7bp/d
long/short — but ~+4–6bp/day gross is **sub-cost** for daily
round-trips, and SET50's version decayed to +0.8bp/d since 2024.
Not independently harvestable; it partly explains why the raw
overnight split looked larger than the tradeable residual.

## Caveats

1. **Open-print convention unverified externally** — moot for trading
   now (verdict is monitor-only), but still worth a check if the
   anomaly re-strengthens.
2. 25yr includes multiple regimes; the per-decade consistency is the
   strongest evidence, not any single year — **and the last 12 months
   broke the pattern on the tradable instrument.**
3. MAI's numbers are inflated by its parabolic run — direction is
   consistent, magnitude is not a forecast.

## Verdict & follow-ups

- **Harvest: NO.** Gross edge < realistic costs at every horizon;
  anomaly decaying; instrument flipped. Do not build a strategy on it.
- **Keep:** the decomposition as *context* — SET index returns
  concentrate overnight, so index-level trend signals partly proxy
  this drift; intraday timing calls on SET have no structural tailwind.
- **Monitor:** add overnight/intraday split to the periodic re-screen
  (cheap: `overnight_decomp.py` on 1h data) — if the 2026 flip
  reverts, revisit. Card OPS-2442 carries the study record.
- The real lesson: **anomaly half-lives are shorter than backtest
  windows suggest** — 25yr of significance bought zero protection
  against a 12-month decay.
