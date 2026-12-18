# Portfolio overlay design — lane allocation, sizing, risk caps

Card: OPS-0140 (consultant-review action item). Status: **design proposal —
capital allocation is Tony's decision; nothing here deploys money.**

## 1. What exists today

All lanes are shadow/paper. No real capital is deployed anywhere. The overlay
question is therefore not "rebalance a portfolio" but "what earns the right to
receive the first probe allocation, and how is size governed afterward."

| lane | instrument | evidence state | tradability |
|---|---|---|---|
| gold-THB | physical baht gold (dealer/Paotang) | 9 variants racing; extgate-gdxgate leads backtest (+68.5bp@21d THB); ~2wk live ledger | yes, THB, no FX leg |
| gold-USD | XAU spot / TFEX | same ledger, USD leg; all accumulate variants ≈0 to +15bp | yes, FX settlement leg unmeasured |
| SET screen | SET50+EXTRA stocks | buy-zone ladder; hostile regime now; backtest inflated by survivorship | yes, THB, T+2 |
| SET trails | per-name ZT12/ZT8 | +5.37%/trade n=2721 backtest; ~2wk live shadow | yes |
| MAI dual-mom | MAI index | **dead** — single-trade anomaly (QC + consultant agree) | indirect only |
| DR80 | US DRs on SET | data harvest only, no screen | thin liquidity except NVDA80 |
| ASX | index only | 4k bars accumulating, zero regime history | no broker decision yet |

## 2. Evidence gates (shadow → probe → core)

A lane earns capital in stages; each stage has an entry bar and a kill bar.

- **probe** (smallest size that survives real costs): ≥30 resolved live
  predictions with positive net expectancy at measured cost, OR ≥20 closed
  shadow trades with profit factor >1.3. Probe size = amount whose total
  loss is acceptable if the lane is self-deception (suggested: ≤2% of
  intended book per lane).
- **core**: probe survives 6 months live without expectancy decay; then
  size to the lane's vol-target weight (§4).
- **kill**: any stage — expectancy ≤0 after costs over the trailing window,
  or a structural break (data feed dies, instrument delisted, rule change).

## 3. Sizing rules

- **Per-lane fixed-fractional**, not equal-weight: weight ∝ lane evidence
  grade (probe < core), capped per lane.
- **Vol targeting per lane** once core: target ~10–15% annualized vol per
  lane, scale = target_vol / realized_vol(60d), bounded [0.25×, 2×] of base
  size. Gold and SET equity vol differ ~2×; equal-notional is wrong.
- **Within-lane caps**: SET screen — max 3 new entries/week, max 25% of lane
  in one sector (financials already dominate SET50); trails — max 8
  concurrent positions, equal-weight within the set.
- **Gold legs are one risk**: THB leg ≈ USD leg × FX. Do not count them as
  two positions; cap combined gold delta at the lane weight. The THB leg's
  real edge (if any) is removing the FX leg, not doubling exposure.

## 4. Cash policy

Default state is **cash**. A lane at zero signals holds cash — there is no
"stay invested" obligation. Cash earns nothing here; that is the price of
only holding positions the ledger has blessed. Revisit only if a lane
reaches core *and* its signal is always-on (none currently are).

## 5. Correlation map (what actually diversifies)

- The 9 gold variants are ~3 families (regime gating / rung geometry / leg
  scope), all on the same XAU series — treat as **one** gold signal with
  model-uncertainty discount, not nine votes.
- SET screen names correlate within sectors; the sector cap exists for this.
- Gold vs SET equity: low/negative correlation in risk-off (gold grinds up
  while equities bear) — this is the portfolio's natural hedge and the main
  argument for running both lanes rather than picking one.
- XAU/USD vs XAU/THB: ~0.9+ correlated; THB leg adds THB-FX noise, not
  diversification.

## 6. What the consultant got right that this doc encodes

- No position sizing existed → §3.
- No concentration cap → §3 sector cap.
- Cash-drag policy undefined → §4.
- Variant zoo looks like 9 signals → §5 treats as ~3.

## 7. Open decisions for Tony

1. Probe size per lane (absolute baht amount or % of book).
2. Whether gold-THB or SET-screen gets the first probe — current evidence
   slightly favors gold-THB accumulate (only positive dec-bp cells) but
   SET trails have the deeper trade-count history.
3. Whether DR80/ASX stay shadow until their screens exist (recommended:
   yes — no screen, no signal, no allocation).
