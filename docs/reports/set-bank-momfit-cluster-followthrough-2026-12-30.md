# BANK momfit-cluster follow-through — 2026-12-30

Card: `bank-momfit-cluster-follow-through-is-th-b4ed92` (OPS-3316).
Parent eval: `set-sector-momfit-cluster-2026-12-22.{md,json}`.
Data: `set_pit_stocks` panel through 2026-12-28 (data-tier mirror) +
Yahoo `.BK` daily raw closes for 2026-12-29 (same source/convention as
`live/set_anomaly_scan.py`); SET 12-29 derived from the scan's reported
`set_mom6m_pct` backout (≈1485.4, +1.1% on the day — flagged derived).
JSON: `set-bank-momfit-cluster-followthrough-2026-12-30.json`.

## Members (corrected vs earlier comms)

Fire = R1 `sector-momfit-cluster` on **2026-12-22**: 5 momentum-fit
(mom6>0) BANK gainer-entries across 2 runs (12-21, 12-22) since
12-15 — reconstructed from `data/set_anomaly_scan/state.json` (tier
mirror; scan job's first committed run is 12-21). Distinct symbols at
fire:

| symbol | first run | chg% | mom6% |
|---|---|---|---|
| TCAP | 12-21 | +2.55 | +32.0 |
| KKP  | 12-21 | +1.90 | +20.6 |
| BBL  | 12-22 | +2.80 | +4.6  |
| TTB  | 12-22 | +1.56 | +8.3  |
| KBANK| 12-22 | +1.22 | +20.4 |

The anomaly kept accumulating members while still firing: **KTB**
joined 12-23, **BAY** 12-29 (KKP re-qualified 12-29) → extended set of
7. Earlier card comms marked SCB/TISCO — neither ever qualified as a
momfit gainer in the triggering runs (they are BANK sector members,
not cluster members); the fire-date set is exactly the 5 above.

## Marks from 12-22 close (fwdN = eval convention `P.shift(-h)/P-1`)

### Fire-5 basket, EW

| horizon | mark date | EW mean | median | hit>0 |
|---|---|---|---|---|
| fwd1 | 12-23 | +0.23% | 0.00% | 0.20 |
| fwd2 | 12-24 | +0.83% | +0.77% | 0.60 |
| fwd3 | 12-25 | +0.94% | +0.46% | 0.80 |
| fwd4 | 12-28 | +0.90% | +0.40% | 0.80 |
| **fwd5** | **12-29** | **+2.72%** | **+2.32%** | **1.00** |

fwd5 per-name: BBL +4.63, BAY-n/a, TTB +3.08, KKP +2.31, KBANK +2.02,
TCAP +1.54 — all five positive; 12-29 was a broad BANK rally (all 9
sector names up; SET +1.1% on the day, breadth 160↑/66↓).

Extended-7 EW fwd5 **+2.86%** (adds KTB +2.06, BAY +4.37), hit 1.00.
BANK sector EW (9 listed names) fwd5 **+2.57%**, hit 1.00.
SET index fwd5 **+2.11%** → basket excess vs market ≈ **+0.6pp**.

## vs eval baselines (`member_stats`, gross)

Fire-day regime = **FLAT** (SET mom6 −8.4%) → dn cells are the honest
comparison; up cells shown for reference. Non-repeat cluster-day.

| cell | fwd5 event mean | fwd5 top-terc momfit | fwd5 all-eligible | fwd21 event mean |
|---|---|---|---|---|
| cluster / up | +0.70% | +0.49% | +0.27% | +2.90% |
| cluster / dn | −0.15% | −0.33% | −0.07% | +1.12% |
| repeat / up | +0.79% | +0.49% | +0.27% | +3.33% |

Observed fire-5 fwd5 **+2.72%** beats every baseline cell by >2pp —
but ~77% of it is the 12-29 beta rally (SET +2.11% same window);
excess ≈ +0.6pp, within single-event noise (member fwd5 dispersion
across history is several pp). Sector level: BANK cluster-day fwd5
baseline (up) +0.48% (n=100) / fwd21 +2.55% (n=100) — observed sector
EW +2.57% at fwd5 is likewise mostly beta.

## Verdict: **persist — provisional (n=1), fwd21 pending**

- Nothing decayed: marks accelerated into fwd5 (0.9% → 2.7% EW), all
  members positive, sector breadth confirmed (9/9 BANK names up).
- Absolute fwd5 is far above every eval baseline in both regimes.
- Not yet "edge confirmed": single event, and the excess-over-market
  is modest (+0.6pp). The eval's own verdict stands — this is sector
  momentum restated, gated FLAT (SET mom6 −3.6% on 12-29, still
  negative → regime6m_gate FLAT), so gated books hold zero positions.
- **fwd21 not answerable until ~2027-01-21/22** (21st trading day
  after fire; only Jan-1 holiday assumed). That mark vs the +2.90%
  up / +1.12% dn event means is the real persist/decay test.

Re-check: mark the same 5 fire-date names (plus KTB/BAY as extended
members) at fwd21 ~mid-Jan; if EW fwd21 ≥ +2% with hit ≥ 0.6 →
persist confirmed; < +1% or majority negative → decay/noise.

## Interim update — fwd21 progress (dispatch 20261230-154711, PM)

Data unchanged since the morning mark — latest close is still
2026-12-29 (12-30 session in progress at write time; tier panel
thru 12-28 + Yahoo 12-29). **5 of 21 trading sessions elapsed.**
Scan state (`data/set_anomaly_scan/state.json`, thru 12-29): no new
BANK members since BAY joined 12-29 — 12-24/25/28 had zero BANK
gainers; the 12-29 run re-qualified BAY+KKP+TTB.

### Accrued vs fwd21 baselines (fire-5 EW = +2.72% at day 5)

| basis | accrued @day5 | fwd21 reference |
|---|---|---|
| member fwd21 event mean — up regime | +2.72% | +2.90% (n=10888) |
| member fwd21 event mean — dn regime | +2.72% | +1.12% (n=1330) |
| BANK cluster-day sector fwd21 — up | sector EW +2.57% | +2.55% (n=100) |

Read: the basket has already banked ~the full dn-regime fwd21
expectation and ~94% of the up-regime mean with 16 sessions to go;
sector-level accrued (+2.57%) already equals the typical BANK
cluster-day *full-horizon* fwd21 (+2.55%).

### Historical analog — sector fwd5 → fwd21 (`cluster_days`)

Conditioning on the observed sector EW fwd5 (+2.57% ≈ the ≥+2.5%
bucket):

| cohort | n | mean fwd21 | median | p25 | hit>0 | frac ≥+2.55% |
|---|---|---|---|---|---|---|
| BANK cluster-days, fwd5 ≥ +2.5% | 23 | +7.33% | +6.99% | +1.78% | 0.83 | 0.75 |
| all sectors, fwd5 ≥ +2.5% | 741 | +7.99% | +6.62% | +1.81% | 0.83 | 0.72 |
| all sectors regime=dn, fwd5 ≥ +2.0% | 80 | +7.33% | +5.95% | +0.77% | 0.80 | — |

Caveats: sector-level (`sec_fwd`) analog, not member-level; all 23
BANK analogs were up-regime days — dn BANK cluster-days n=3, so no
regime-matched sector analog exists (the dn pooled row is the
honest regime proxy); dispersion is wide (BANK bucket min −8.8% /
max +25.1%); ~77% of accrued gain is the 12-29 beta rally (SET
+2.11% fwd5). Treat as a momentum-persistence prior, not a forecast.

### Verdict unchanged: persist — provisional (n=1)

Nothing in the interim data argues decay; nothing yet distinguishes
persist from a hot beta week. The fwd21 mark (~2027-01-21/22 —
21st trading day after fire, only Jan-1 holiday assumed) remains
the decider and is delegated to time-gated card
`bank-momfit-cluster-fwd21-recheck-2027-01-21` (filed unarmed;
release `do=queue` on/after 2027-01-21).
