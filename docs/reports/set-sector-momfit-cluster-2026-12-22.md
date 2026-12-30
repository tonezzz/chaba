# SET sector-momfit-cluster eval — 2026-12-22

Card: `set-anomaly-sector-bank` — recurring anomaly R1
(`sector-momfit-cluster`) fired by `live/set_anomaly_scan.py`:
5 momentum-fit (mom6>0) BANK gainers across 2 runs since 2026-12-15
(sibling triggers: TRANS x5, FOOD x3). Regime context at fire time:
**FLAT** (SET mom6 −8.4%), dual-mom long=False.

Script: `experiments/gold-thb-usd-causality/research/set_sector_momfit_cluster_eval.py`
— extends the OPS-2601 loaders (`set_daily_gainer_eval.py` /
`set_sector_rotation.py`). JSON: `set-sector-momfit-cluster-2026-12-22.json`.
Window 2007-01-03 → 2026-12-18 (tier panel end), 4860 trading days,
288 PIT-union symbols, cost 0.15%/unit-turnover.

## Event definition

Atomic event = **cluster day**: ≥3 eligible PIT-member stocks in one
fine sector with daily ret ≥ +3% AND stock mom6 (126d) > 0 on the same
day. **Repeat cluster** = cluster day with another cluster day in the
same sector within the prior 7 calendar days (the R1 recurrence rule
at day resolution). 3,105 cluster-days / 1,621 repeat-cluster-days
across 19 sectors in history. Caveat: the scan's "gainer" is top-25 by
daily change (no magnitude floor); the eval uses ≥+3% — stricter, and
the tradeable subset.

## Results

### Member stocks (the cluster names themselves), fwd returns, gross/net-of-0.15%

fwd21, regime-split:

| event | regime | n | event mean | top-terc momfit-gainer baseline | all-eligible baseline |
|---|---|---|---|---|---|
| cluster | up | 10,888 | **+2.90 / +2.75** | +2.39 / +2.24 | +0.94 / +0.79 |
| repeat | up | 6,332 | **+3.33 / +3.18** | +2.39 / +2.24 | +0.94 / +0.79 |
| cluster | dn | 1,330 | +1.12 / +0.97 | +0.35 / +0.20 | +0.02 / −0.13 |
| repeat | dn | 406 | +1.93 / +1.78 | +0.35 / +0.20 | +0.02 / −0.13 |

fwd1/fwd5 show the same ordering with smaller spreads (cluster fwd5 up
+0.70% vs top-terc baseline ≈ +0.6%; fwd1 ≈ +0.12% ≈ baseline — no
day-1 edge at this horizon definition).

### Sector level (EW sector fwd after cluster days)

| event | regime | n | sec fwd21 mean | top-terc sector-day baseline | all-sector baseline |
|---|---|---|---|---|---|
| cluster | up | 2,710 | **+1.87%** | +1.53% | +0.62% |
| repeat | up | 1,505 | **+2.26%** | +1.53% | +0.62% |
| cluster | dn | 386 | +0.32% | +0.21% | +0.30% |
| repeat | dn | 114 | +1.20% | +0.21% | +0.30% |

BANK specifically (the card's trigger sector): 103 cluster-days
all-time; up-regime sec fwd21 mean **+2.55%** (n=100, median +2.16%)
vs the +1.53% top-tercile baseline — above the cross-sector cluster
mean (+1.87%) but below CONMAT (+5.60%), ETRON (+4.28%) and CONS
(+3.12%); repeat BANK clusters n=29 mean +5.49% (small n,
in-sample). Per-day rows in JSON `cluster_days` / `bank_clusters`.

### Tradeable single-leg sim (long EW cluster-member basket, h-day hold,
SET-mom6 regime gate lagged 1d, net of turnover)

| event | h | gated net Sharpe | net ann% | net maxDD | avg names |
|---|---|---|---|---|---|
| cluster | 1 | −1.41 | −44.7 | −95.8% | 2.2 |
| cluster | 5 | +0.27 | +3.8 | −63.1% | 9.6 |
| cluster | 21 | **+1.04** | +22.3 | −29.5% | 26.5 |
| repeat | 1 | −0.96 | −37.5 | −86.0% | 1.3 |
| repeat | 5 | +0.65 | +16.5 | −43.5% | 5.4 |
| repeat | 21 | **+1.06** | +25.3 | −51.8% | 15.1 |

## Verdict

**No new tradeable edge — the cluster is a restatement of the
already-adjudicated continuation phenotype, and it fired in a regime
where every gated variant is flat.**

1. The cluster conditioning adds only a **modest increment** over the
   OPS-2601 continuation cell: +0.3–0.9pp fwd21 (member level,
   up-regime) and +0.3–0.7pp (sector level) vs the top-tercile
   momfit-gainer / top-tercile-sector baselines. Recurrence
   (repeat-cluster) is directionally stronger but on smaller n.
2. The increment exists **only in up regimes** for practical purposes
   — the gated h21 sim's entire return stream comes from up-regime
   windows; in the current FLAT regime (SET mom6 −8.4%) the sim holds
   zero positions. Same gate structure as sector-mom12 and
   set-daily-gainer-ls.
3. The sim numbers (+22–25% ann, Sharpe ~1.05 net) are in-sample,
   overlapping-event, non-PIT-sector-map — identical caveats to the
   parent evals; they do not clear the bar for a new paper ledger, and
   they are strictly weaker than just running the already-registered
   candidates' gates.
4. Today's actual mix was dead-cat-dominated (10/25 dead_cat vs 6
   continuation) — the short/reversion leg of that phenotype is
   **already REJECTED** (`set-daily-gainer-ls`, OPS-2638: borrow
   coverage ~47% < 50% bar, borrow-masked net Sharpe < 1.0). The
   BANK cluster members today (BBL/TTB/KBANK) are the continuation
   phenotype in a top-tercile sector (BANK mom12 rank 5/17) — exactly
   the cell OPS-2601 already priced at +2.40% fwd21 vs +1.90%
   baseline.

**Recommendation: close.** No registry change — `set-daily-gainer-ls`
stays `reject`, `sector-mom12-ls` stays `candidate` with its live
paper ledger; this eval is logged as evidence that anomaly-scan R1
sector clusters carry no independent edge beyond those books. If R1
keeps firing monthly it is measuring sector momentum, which the
sector-mom12 ledger already marks daily.

## Caveats

- Sector map is the CURRENT snapshot (`set_pit_sectors.csv`), not PIT —
  same limitation as OPS-2601.
- Overlapping cluster windows correlate events; cell n are events, not
  independent bets.
- Scan "gainer" = top-25 by chg (no floor); eval used ≥+3% — the
  recurrence signal may include smaller pops not captured here.
- Panel ends 2026-12-18 (data-tier mirror); the 12-22 cluster itself is
  out-of-sample-by-one-day and unverifiable until the next mirror.

## TRANS addendum — card `set-anomaly-sector-trans` (2026-12-22)

The same R1 rule fired for TRANS (5 mom6>0 gainers across 2 runs since
2026-12-15; sibling of the BANK trigger this report was written for).
Per-sector cut of `cluster_days` (sector EW fwd21, n=151 TRANS
cluster-days all-time, 59 repeat):

| event | regime | n | sec fwd21 mean | hit>0 |
|---|---|---|---|---|
| cluster | up | 77 | **−0.50%** | 0.47 |
| cluster | dn | 15 | −1.19% | 0.33 |
| repeat | up | 55 | **+1.79%** | 0.60 |
| repeat | dn | 4 | −1.41% | 0.25 |

TRANS is **mid-pack, not a standout**: repeat-up +1.79% sits below the
all-sector repeat-up mean (+2.26%) and far below BANK (+5.49%),
CONMAT (+5.20%), CONS (+4.10%); non-repeat cluster days in up regimes
are outright negative (−0.50%). First-time TRANS clusters carry no
sector-level edge even before costs.

Today's members sharpen the picture: RCL (+3.0%, mom6 +28.5) and PRM
(+2.5%, mom6 +3.4) are both `sector_laggard` with TRANS sec_rank
16/17 — the sector sits near the bottom of the sector-mom ranking, so
the names fail the OPS-2601 continuation cell (which requires a
top-tercile sector) regardless of stock-level momentum. Regime is
FLAT (SET mom6 −8.4%), so every gated variant holds zero positions.

**Verdict: close — already adjudicated.** The parent eval's "no new
tradeable edge" verdict applies; TRANS adds no independent signal.
No registry change.

## ENERG addendum — card `set-anomaly-sector-energ` (2026-12-23)

The same R1 rule fired for ENERG (6 mom6>0 gainers across 2 runs since
2026-12-16; today's cluster members RPC +2.6%/mom6 +8.3, AI +1.8%/+17.4,
BAFS +1.6%/−6.7 dead_cat; ENERG sec_rank 4/17, top tercile). Per-sector
cut of `cluster_days` (sector EW fwd21, n=571 ENERG cluster-days
all-time, 370 repeat):

| event | regime | n | sec fwd21 mean | med | hit>0 |
|---|---|---|---|---|---|
| cluster | up | 152 | +0.50% | +0.76% | 0.53 |
| cluster | dn | 50 | −0.03% | −0.97% | 0.42 |
| repeat | up | 333 | **+1.26%** | +0.89% | 0.58 |
| repeat | dn | 36 | +1.26% | +1.52% | 0.56 |

ENERG is **below the all-sector cluster mean**: repeat-up +1.26% vs
+2.26% cross-sector, and far below the standout sectors (BANK +5.49%,
CONMAT +5.20%, CONS +4.10%). Non-repeat cluster days in up regimes are
barely positive (+0.50%, hit>0 0.53 — coin-flip). The dn-regime repeat
cell (+1.26%, n=36) is the only cell at/above baseline, but dn-regime
positions are gated out by the SET-mom6 regime filter anyway, and n is
small.

Today's tape adds a caution flag the BANK/TRANS days didn't have: the
same top-tercile ENERG sector is printing **both** gainers and heavy
losers simultaneously (SUPER −8.3% breakdown, TOP/GPSC/BGRIM −3 to
−4% pullbacks all ENERG 4/17,T) — intra-sector dispersion, not clean
sector momentum. Regime remains FLAT (SET mom6 −8.4%), so every gated
variant holds zero positions regardless.

**Verdict: close — already adjudicated.** The parent eval's "no new
tradeable edge" verdict applies; ENERG adds no independent signal and
is weaker than the cross-sector repeat-cluster average. No registry
change.

## INSUR addendum — card `set-anomaly-sector-insur` (2026-12-24)

The same R1 rule fired for INSUR (3 momentum-fit gainers across 3 runs
since 2026-12-16; today's cluster member THRE +28.6%/mom6 +25.0,
INSUR sec_rank 15/17 bottom tercile; the only other INSUR name on the
tape, BLA +1.5%, is mom6 −13.1 `dead_cat` — not momfit). Per-sector
cut of `cluster_days` (sector EW fwd21):

| event | regime | n | sec fwd21 mean | med | hit>0 |
|---|---|---|---|---|---|
| cluster | up | 8 | +1.99% | **+0.00%** | 0.38 |
| cluster | dn | 1 | +0.00% | +0.00% | 0.00 |
| repeat | — | **0** | — | — | — |

INSUR is the **thinnest cluster sector in the panel**: 9 cluster-days
all-time (next-rarest PETRO 11, vs PROP 606 / ENERG 573), and the only
sector with **zero repeat-cluster-days ever**. Five of the nine events
print exactly 0.00% sector fwd21 — the mean (+1.99%) is carried by two
events (2024-09-06 +12.42%, 2024-09-25 +3.40%); the rest are flat-to-
negative. There is no historical instance of the eval-level pattern
the anomaly claims to detect recurring — the scan's "across 3 runs"
counts top-25-list appearances (no magnitude floor, small sector), not
≥3-name ≥+3% cluster days, so R1 firing here is list-membership noise.

Today's tape fails the tradeable cells twice over: THRE's sector is
bottom-tercile by sector momentum (15/17 — same failure mode as
TRANS 16/17), and regime is FLAT (SET mom6 −8.4%), so every gated
variant holds zero positions regardless.

**Verdict: close — already adjudicated, and weaker than siblings.**
The parent eval's "no new tradeable edge" verdict applies; INSUR adds
no independent signal and has effectively no eval-level history to
support one (n=9, n_repeat=0, median fwd21 = 0). No registry change.

## PROP addendum — card `set-anomaly-sector-prop` (2026-12-23)

The same R1 rule fired for PROP (3 mom6>0 gainers across 2 runs since
2026-12-16; sibling of the BANK/TRANS/FOOD triggers). Per-sector cut of
`cluster_days` (sector EW fwd21, n=606 PROP cluster-days all-time,
419 repeat — one of the largest sector samples):

| event | regime | n | sec fwd21 mean | hit>0 |
|---|---|---|---|---|
| cluster | up | 558 | **+2.53%** | 0.57 |
| cluster | dn | 46 | +1.22% | 0.52 |
| repeat | up | 403 | **+2.93%** | 0.58 |
| repeat | dn | 16 | +3.50% | 0.69 |
| non-repeat | up | 155 | +1.51% | 0.55 |
| non-repeat | dn | 30 | +0.00% | 0.43 |

PROP is **above the all-sector mean but not an outlier**: repeat-up
+2.93% sits between the all-sector repeat-up mean (+2.26%) and the
standouts (BANK +5.49%, CONMAT +5.20%, CONS +4.10%). First-time PROP
clusters carry only +1.51% in up regimes — below the all-sector cluster
mean (+1.87%) — so the recurrence conditioning is doing the work, same
as every other sector. Today's member (MJD +26.9%, mom6 +6.5) is
`sector_laggard` phenotype with PROP sec_rank 12/17 — mid-pack, and the
regime is FLAT (SET mom6 −8.4%), so every gated variant holds zero
positions regardless.

**Verdict: close — already adjudicated.** The parent eval's "no new
tradeable edge" verdict applies; PROP adds no independent signal. The
repeat-cluster strength is real but regime-gated and in-sample — same
caveats as BANK/TRANS. No registry change.

## COMM addendum — card `set-anomaly-sector-comm` (2026-12-24)

The same R1 rule fired for COMM (3 mom6>0 gainers across 3 runs since
2026-12-17: SINGER 12-21, MIDA 12-23, CRC 12-24 — each ~+2% daily pops,
all `sector_laggard` phenotype at COMM sec_rank 13/17, sec_mom12
+17.4%). Per-sector cut of `cluster_days` (sector EW fwd21,
n=258 COMM cluster-days all-time, 105 repeat):

| event | regime | n | sec fwd21 mean | median | hit>0 |
|---|---|---|---|---|---|
| cluster | up | 111 | +1.32% | +0.52% | 0.52 |
| cluster | dn | 41 | +1.78% | +0.46% | 0.59 |
| repeat | up | 92 | **+0.19%** | +1.00% | 0.58 |
| repeat | dn | 13 | +3.56% | +5.09% | 0.77 |

COMM is **below the all-sector baseline in both cells**: repeat-up
+0.19% vs the +2.26% cross-sector repeat-up mean, and first-time
cluster-up +1.32% vs +1.87%. The 7-day recurrence conditioning that
helps BANK/PROP/CONS actively *fails* for COMM — the anomaly's own
sector shows no continuation drift even before the regime gate. The
only bright cell (repeat/dn, n=13) is tiny and counter-regime. Today's
members are `sector_laggard` — they fail the OPS-2601
top-tercile-sector continuation cell — and the scan's ~+2% pops sit
under the eval's +3% cluster-day floor, so this trigger likely never
even maps to an eval event. Regime is FLAT (SET mom6 −7.6%), so every
gated sim variant holds zero positions regardless.

**Verdict: close — already adjudicated, and weaker than the parent
average.** No registry change; the dead-cat/reversion leg remains
REJECTED (`set-daily-gainer-ls`, OPS-2638). If R1 keeps filing COMM
cards, the scan's recurrence rule is measuring run-to-run gainer
overlap in a mid-pack sector, not a tradeable cluster.
## FIN addendum — card `set-anomaly-sector-fin` (2026-12-24)

The same R1 rule fired for FIN (3 mom6>0 gainers across 2 runs since
2026-12-17 — ASP/KTC on 12-22, GBX on 12-24; FIN sec_rank 17/17 =
weakest sector, sec_mom12 −4.4%). Per-sector cut of `cluster_days`
(sector EW fwd21, n=240 FIN cluster-days all-time, 119 repeat):

| event | regime | n | sec fwd21 mean | median | hit>0 |
|---|---|---|---|---|---|
| cluster | up | 105 | +1.13% | +0.00% | 0.41 |
| cluster | dn | 16 | **−6.24%** | −1.99% | 0.25 |
| repeat | up | 114 | **+0.48%** | +0.00% | 0.41 |
| repeat | dn | 5 | −3.94% | −7.36% | 0.20 |

FIN is **below the all-sector baseline in every cell** and the worst
of the adjudicated sectors: repeat-up +0.48% vs the +2.26%
cross-sector repeat-up mean (BANK +5.49%, CONS +4.10%, PROP +2.93%);
first-time cluster-up +1.13% vs +1.87%. Down-regime FIN cluster days
are outright toxic (−6.24% mean, 25% hit rate). The anomaly's own
sector carries no continuation drift — the R1 recurrence rule is
measuring overlapping gainer lists in the weakest momentum sector on
the board, not a tradeable cluster.

Today's surface is also misleading: the two big FIN pops (BYDH +32%,
FNS +30%) are `dead_cat` with mom6 < 0 — they are NOT the momfit
cluster members, and the dead-cat reversion leg is already REJECTED
(`set-daily-gainer-ls`, OPS-2638). GBX (+3.6%, mom6 +1.8) is the only
today momfit FIN name and sits at the bottom of the sector ranking.
Regime is FLAT (SET mom6 −7.6%), so every gated sim variant holds zero
positions regardless.

**Verdict: close — already adjudicated, and the weakest sector cut yet.
** No registry change; `set-daily-gainer-ls` stays `reject`,
`sector-mom12-ls` stays `candidate`. If R1 keeps filing FIN cards, the
scan's recurrence rule is firing on the sector least likely to
continue.
## CONS addendum — card `set-anomaly-sector-cons` (2026-12-24)

The same R1 rule fired for CONS (3 mom6>0 gainers across 3 runs since
2026-12-17). Per-sector cut of `cluster_days` (sector EW fwd21, n=300
CONS cluster-days all-time, 181 repeat):

| event | regime | n | sec fwd21 mean | median | hit>0 |
|---|---|---|---|---|---|
| cluster | up | 104 | +1.43% | +0.26% | 0.51 |
| cluster | dn | 15 | −0.37% | +0.00% | 0.47 |
| repeat | up | 179 | **+4.10%** | +3.70% | 0.62 |
| repeat | dn | 2 | +4.79% | +4.79% | 1.00 |

CONS is the **best-conditioned sector cut yet**: repeat-up +4.10% vs
the +2.26% cross-sector repeat-up mean — second only to BANK (+5.49%)
among adjudicated sectors, and the only one with n=179 repeat-up days
and a 62% hit rate. First-time cluster-up (+1.43%) is still below the
+1.87% all-sector cluster-up mean, so the edge is concentrated in the
*recurrence* cell — exactly what R1 measures. Down-regime CONS cluster
days are flat (−0.37%), not toxic.

But the trigger itself is degenerate: the "3 momentum-fit gainers"
are the **same stock three days running** — SOLAR +3.1% (12-22),
+9.4% (12-23), +11.4% (12-24) with mom6 climbing 37.5 → 45.8 → 69.6.
One momentum runner re-qualifying daily is not a sector cluster; the
scanner counts gainer-*entries*, not distinct names. And even taking
the sector-level +4.10% at face value, it is sector momentum — the
book `sector-mom12-ls` already carries as `candidate`, gated FLAT
(SET mom6 −7.6%) so every sim variant holds zero positions today.
The other CONS names on the 12-24 board (TRC +8.7%, ITD +3.5%) are
`dead_cat` with mom6 < 0 — not cluster members; dead-cat reversion
stays REJECTED (`set-daily-gainer-ls`, OPS-2638).

**Verdict: close — already adjudicated.** The per-sector history is
the strongest of any R1 card (repeat-up +4.10%, n=179), which argues
FOR keeping `sector-mom12-ls` as the vehicle rather than filing
anomaly cards — R1 recurrence adds no instrument beyond it. If the
scan keeps emitting single-name "clusters", the dedup fix (count
distinct symbols per sector-window, or require ≥2 names) belongs on
the scanner card, not here. No registry change; `set-daily-gainer-ls`
stays `reject`, `sector-mom12-ls` stays `candidate`.
## ETRON addendum — card `set-anomaly-sector-etron` (2026-12-25)

The same R1 rule fired for ETRON (4 mom6>0 gainer-entries across 2
runs since 2026-12-18 — SMT/KCE on 12-21, KCE/HANA on 12-25; 3
distinct symbols, all `continuation`). Per-sector cut of
`cluster_days` (sector EW fwd21, n=117 ETRON cluster-days all-time,
48 repeat):

| event | regime | n | sec fwd21 mean | median | hit>0 |
|---|---|---|---|---|---|
| cluster | up | 53 | +3.06% | +1.04% | 0.59 |
| cluster | dn | 14 | +2.52% | +1.73% | 0.57 |
| repeat | up | 41 | **+5.86%** | +3.70% | 0.63 |
| repeat | dn | 6 | +3.88% | +6.57% | 0.67 |

ETRON is the **strongest sector cut yet at sector level**: repeat-up
+5.86% edges BANK (+5.49%, n=29) and CONS (+4.10%, n=179) — the only
sector with n≥29 repeat-up days above the +2.26% cross-sector mean —
and it is the only adjudicated sector whose cluster days carry
positive fwd21 drift in *both* regimes (down-regime repeat +3.88%,
n=6; first-time +2.52%, n=14 — small n, but not toxic like FIN's
−6.24%). The trigger names are genuine momentum: KCE mom6 +56.8 /
mom12 +190.7, HANA mom6 +20.8 / mom12 +184.9, SMT mom6 +57.8 /
+61.9 — a real continuation cluster, unlike CONS's single-name
repeat or FIN's dead-cat pops. ETRON sits at sec_rank 2/17
(sec_mom12 +93.5%, top tercile) today.

The caveat is unchanged: this is **sector-level** drift — the same
exposure `sector-mom12-ls` already carries as `candidate`, and
regime is FLAT (SET mom6 −6.7%, dual-mom long=False), so every
gated sim variant holds zero positions regardless. Member-level
edge remains the modest OPS-2601 increment, not a new instrument.
DELTA (+3.5%, mom6 −43.1) tops today's ETRON gainer list but is
`dead_cat` — not a cluster member; dead-cat reversion stays
REJECTED (`set-daily-gainer-ls`, OPS-2638).

**Verdict: close — already adjudicated.** If anything, ETRON is the
best evidence yet that the recurring-cluster signal is just sector
momentum restated: the strongest sector cut belongs to the
`sector-mom12-ls` book, not to anomaly cards. No registry change;
`set-daily-gainer-ls` stays `reject`, `sector-mom12-ls` stays
`candidate`. If R1 keeps filing ETRON cards while the sector stays
top-tercile, that is the sector-mom12 book working as designed.
## AUTO addendum — card `set-anomaly-sector-auto` (2026-12-28)

The same R1 rule fired for AUTO (3 mom6>0 gainer-entries across 3
runs since 2026-12-21 — AH +1.6%/mom6 +13.6 on 12-22, AH
+2.88%/mom6 +13.4 on 12-23, TRU +2.12%/mom6 +1.0 on 12-28; 2
distinct symbols, all `sector_laggard`; AUTO sec_rank=None/17 —
unranked, sec_top_tercile False). Per-sector cut of `cluster_days`
(sector EW fwd21, n=27 AUTO cluster-days all-time, 6 repeat):

| event | regime | n | sec fwd21 mean | median | hit>0 |
|---|---|---|---|---|---|
| cluster | up | 17 | +1.69% | +0.00% | 0.18 |
| cluster | dn | 4 | −2.52% | +0.00% | 0.00 |
| repeat | up | 6 | **+8.70%** | +8.75% | 0.83 |
| repeat | dn | 0 | — | — | — |

AUTO is a **thin-history sector** (27 cluster-days, next-rarest tier
with INSUR n=9 / PETRO n=11) whose headline +8.70% repeat-up mean
is **five of six events clustered in Aug–Oct 2009** (the sixth,
2020-11-26, prints exactly 0.00%); the last AUTO cluster day in the
panel is 2022-11-25 — over four years ago. There is no recent
eval-level recurrence for R1 to be measuring. Today's trigger is
list-membership noise on small pops (+1.6/+2.9/+2.1%, all under
the eval's +3% cluster-day floor) in an unranked sector — the names
fail the OPS-2601 top-tercile-sector continuation cell regardless
of stock momentum, and TRU's mom6 +1.0 barely clears the momfit
bar. NEX (+2.5%, mom6 −18.8 `dead_cat`) tops today's AUTO gainer
list but is not a cluster member; dead-cat reversion stays REJECTED
(`set-daily-gainer-ls`, OPS-2638). Regime is FLAT (SET mom6 −6.7%,
dual-mom long=False), so every gated sim variant holds zero
positions regardless.

**Verdict: close — already adjudicated, weakest-evidence tier.** The
parent eval's "no new tradeable edge" verdict applies; AUTO adds no
independent signal and its repeat-cell mean rests on n=6 mostly-2009
events. No registry change; `set-daily-gainer-ls` stays `reject`,
`sector-mom12-ls` stays `candidate`.
## PETRO addendum — card `set-anomaly-sector-petro` (2026-12-28)

The same R1 rule fired for PETRO (3 mom6>0 gainer-entries across 2
runs since 2026-12-21 — GGC +1.57%/mom6 +85.6 on 12-25, IVL
+1.78%/mom6 +4.1 and PTTGC +1.37%/mom6 +12.4 on 12-28; 3 distinct
symbols, all `continuation`). Per-sector cut of `cluster_days`
(sector EW fwd21, n=11 PETRO cluster-days all-time, 1 repeat —
tied with INSUR n=9 as the thinnest sector samples):

| event | regime | n | sec fwd21 mean | median | hit>0 |
|---|---|---|---|---|---|
| cluster | up | 11 | +7.44% | +4.77% | 0.82 |
| cluster | dn | 0 | — | — | — |
| repeat | up | 1 | +25.94% | +25.94% | 1.00 |
| repeat | dn | 0 | — | — | — |

PETRO's headline numbers are the **best raw means of any adjudicated
sector** (cluster-up +7.44% vs +1.87% cross-sector; the single repeat
day +25.94%) — but the sample is the thinnest on the board and the
mean is two 2010 events (2010-11-02 +25.27%, 2010-11-03 +25.94%,
the panel's only PETRO repeat pair). Ex-2010 the 7 remaining cluster
days are 7/7 positive, mean +5.34%, median +4.77% — genuinely firm,
but n=7 spread across 2011/2017/2020-21/2026-03 with a five-year
drought (2021-01 → 2026-03) between the 2020 cluster and the most
recent one. There is effectively **no eval-level recurrence history**
for R1 to be measuring: the scan's "across 2 runs" is top-25-list
overlap of three small pops (+1.4–1.8%, all under the eval's +3%
cluster-day floor), not ≥3-name cluster days.

Today's trigger is nonetheless the cleanest cell-fit of any sibling:
PETRO sits at sec_rank 3/17 (sec_mom12 +69.8%, top tercile) and all
three members are `continuation` with positive mom6 — the names pass
the OPS-2601 continuation cell on both stock and sector momentum.
GGC's mom6 +85.6 is real momentum, not a dead-cat pop. The edge that
cell carries is already priced (+2.40% fwd21 vs +1.90% baseline,
OPS-2601) and regime is FLAT (SET mom6 −6.7%, dual-mom long=False),
so every gated sim variant holds zero positions regardless.

**Verdict: close — already adjudicated.** The parent eval's "no new
tradeable edge" verdict applies; PETRO adds no independent signal —
its strong thin-sample means restate sector momentum, which the
`sector-mom12-ls` book already carries as `candidate`. No registry
change; `set-daily-gainer-ls` stays `reject`, `sector-mom12-ls`
stays `candidate`. If R1 keeps filing PETRO cards while the sector
stays top-tercile, that is the sector-mom12 book working as
designed.
## MEDIA addendum — card `set-anomaly-sector-media` (2026-12-29)

The same R1 rule fired for MEDIA (3 mom6>0 gainer-entries across 2
runs since 2026-12-22 — PLANB +1.94%/mom6 +73.6 on 12-24; MAJOR
+3.81%/mom6 +44.1 and PLANB +3.05%/mom6 +82.4 on 12-29; 2 distinct
symbols, both `sector_laggard`). Per-sector cut of `cluster_days`
(sector EW fwd21, n=37 MEDIA cluster-days all-time, 6 repeat):

| event | regime | n | sec fwd21 mean | median | hit>0 |
|---|---|---|---|---|---|
| cluster | up | 35 | +0.97% | +0.42% | 0.51 |
| cluster | dn | 2 | +2.94% | +2.94% | 0.50 |
| repeat | up | 6 | **−0.09%** | −1.06% | 0.33 |
| repeat | dn | 0 | — | — | — |

MEDIA is **the only adjudicated sector whose repeat-up cell is
negative**: −0.09% vs the +2.26% cross-sector repeat-up mean — worse
than COMM (+0.19%, previously the weakest positive). The six
repeat-up days span 2009→2026 with no clustering (2009-09, 2017-05,
2020-12, 2024-12, 2025-01, 2026-07), so the −0.09% is thin-n noise
directionally, not a stable anti-signal — but there is plainly **no
recurrence-conditioned drift** for R1 to be measuring. First-time
cluster-up +0.97% also sits below the +1.87% all-sector cluster-up
mean. The last eval-level MEDIA cluster day is 2026-08-17 — over
four months before this trigger.

Today's trigger is small-pop list overlap: PLANB (+1.9%/+3.1%) and
MAJOR (+3.8%) — only MAJOR clears the eval's +3% floor, and both are
`sector_laggard` in a mid-pack sector (MEDIA sec_rank 7/17, sec_mom12
+32.3%, top_tercile False), failing the OPS-2601 top-tercile-sector
continuation cell on the sector leg regardless of stock mom6. VGI
(+7.3%) tops today's MEDIA gainer list but is `dead_cat` with
mom6 −0.0 — not a cluster member; dead-cat reversion stays REJECTED
(`set-daily-gainer-ls`, OPS-2638). Regime is FLAT (SET mom6 −3.6%,
dual-mom long=False), so every gated sim variant holds zero positions
regardless.

**Verdict: close — already adjudicated, weakest repeat cell yet.**
The parent eval's "no new tradeable edge" verdict applies; MEDIA adds
no independent signal and is the first sector cut where recurrence
conditioning shows zero (negative) drift. No registry change;
`set-daily-gainer-ls` stays `reject`, `sector-mom12-ls` stays
`candidate`.
