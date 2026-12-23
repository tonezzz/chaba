# SET index reconstitution event study — 2026-12-16

Card: `set-index-reconstitution-event-study-do-eb53cc` (OPS-2624).
Machine-readable artifact: `set-index-reconstitution-2026-12-16.json`
(same directory). Eval code:
`experiments/gold-thb-usd-causality/research/set_recon_event.py`.
Event-level detail: `data/set_recon_events_detail.csv` (gitignored lab
data on tony-dell).

## Verdict (up front)

**The classic index-effect pattern exists in raw CARs but mostly does
NOT survive placebo correction — verdict: WEAK, short-side only.**

- Raw announcement-window CARs (published era 2015+, n≈290 adds /
  277 drops): adds **+2.9%** (t=4.2), drops **−2.4%** (t=−3.9);
  review-clustered t = +3.7 / −3.0 over 48 index-reviews. Volume
  response is real: 1.6–1.8× median dollar volume over days 0–5.
- But per-event placebo (same symbol, same calendar year, random
  dates, same windows): adds **+0.8%** (t=1.2), drops **−1.0%**
  (t=−1.5). Most of the raw CAR is these names' own drift — index
  adds are already-momentum names (+1.5% abnormal in the 10 days
  *before* announcement), drops already fading.
- The tradeable variant (buy announced adds / short announced drops,
  enter open of day-after-announcement, exit at effective close, net
  of 0.15%/side + 3.5%/yr borrow) is the strongest form: **combined
  +1.65%/review, t=3.2, 71% positive, n=48 reviews** — but the
  placebo-corrected per-position alpha is only ~**+0.6% combined**
  (drops +0.9% t=1.9, adds +0.2% n.s.). Roughly a third to half of the
  measured edge is event-specific; the rest is window drift.
- Regime conditioning helps interpretation: shorting drops earns in
  BOTH regimes but is strong only in SET mom6<0 (+3.8%/event, t=5.0);
  buying adds only works in mom6>0 (+2.3%/event, t=1.7; −1.7%,
  t=−2.5 in down markets).
- It IS a calendar-known edge (semi-annual reviews, announced
  ~2–4 weeks before the effective date) — but the harvestable margin
  is thin and concentrated in the short leg, which carries borrow
  availability/recall risk (see `set-ls-expression-feasibility-
  2026-12-15.md`). Not a standalone candidate; plausible input to a
  reconstitution-timing overlay or the gated sector-LS book.

## What the file carries (dates)

`rosters.jsonl`: 110 records = 55 semi-annual periods (2005-H1 →
2026-H2) × 2 indices. Per record: `period_start`/`period_end` = the
document's own "for calculating the index during X–Y" line — that IS
the effective window (e.g. H1-2024 starts Jan 2, first trading day).
`published` = "Published on"/"Update on" date = announcement — but
**only for the PDF era (2015+)**; the XLS era (2005–2014, 40 records)
carries no publish date, so announcement-window stats cover 24 periods
(2015-H1 → 2026-H2) and effective-window stats cover all 54 transitions.

Event construction mirrors `live/build_set_constituents_pit.py`:
announced roster = latest doc published *before* period_start
(pre-effective revisions like H1-2016-Merger included); final roster =
last doc published *inside* the period. Adds/drops = announced_P vs
final_{P−1}. Intra-period "revised"/"update" files (HEMRAJ-out,
mergers, delistings — 45 doc-diffs) are corporate-action events,
reported separately as `special_*`, not part of the scheduled-review
stats.

## Method

- Abnormal return = stock close-close return − SET index return
  (`data/set.csv`), market-adjusted. Windows [−10,+10] trading days
  around (a) announcement trading day = first td ≥ `published`,
  (b) effective trading day = first td ≥ `period_start`.
- Prices: `data/set_pit_stocks/<SYM>.csv` (siamchart EOD archive —
  delisted names end at delisting, no survivorship bias). Era alias
  `1`→`TRUE` (PIT builder) + `CP7-11`→`CPALL` (verified rename).
- Trade sim: enter at **open of first trading day after** the
  announcement date (no same-day publication-timing assumption),
  exit at close of effective+{0,5,10} td. Per-review equal-weight;
  costs 0.15%/side; borrow 3.5%/yr on shorts (~20-day holds ≈ 0.27%).
- Short eligibility (April-2025 rule, KorSor.(Wor) 004/2025 eff.
  2025-04-16 — verified in `set-ls-expression-feasibility-2026-12-15.md`):
  announcements before that date → all former-index names assumed
  eligible (old rules covered large caps); after → short allowed only
  while the symbol remains a SET100 member per
  `set_constituents_pit.csv` spells; SET100 leavers must cover before
  the effective day. Binds on only **13 trades** (small post-2025
  sample).
- Regime: SET trailing-6m return at entry > 0. Size: median
  close×volume over 60 td pre-announcement, terciles (edges ≈
  40M / 121M THB daily).
- Placebo: per-event K=10 same-year random dates (CAR) and K=5
  same-symbol random entries with identical hold/direction/costs
  (trades); diff = real − mean(placebo).

## Results — event study

Scheduled adds/drops, announcement anchor (published era only):

| kind | index | n | CAR[−10,+10] | t | CAR[0,+10] | t | relvol 0–5 |
|---|---|---|---|---|---|---|---|
| add | SET50 | 92 | +3.9% | 3.3 | +2.4% | 3.0 | — |
| add | SET100 | 198 | +2.4% | 2.8 | +0.9% | 1.6 | — |
| add | ALL | 290 | **+2.9%** | **4.2** | +1.4% | 3.0 | 1.57× |
| drop | SET50 | 87 | −3.5% | −3.1 | −2.5% | −3.1 | — |
| drop | SET100 | 190 | −1.9% | −2.7 | −2.5% | −5.6 | — |
| drop | ALL | 277 | **−2.4%** | **−3.9** | −2.5% | −6.3 | 1.81× |

Effective anchor (all 54 transitions, incl. XLS era):

| kind | n | CAR[−10,+10] | t | CAR[0,+10] | t |
|---|---|---|---|---|---|
| add | 511 | +0.5% | 0.9 | −0.9% | −2.2 |
| drop | 473 | −1.0% | −1.8 | +1.2% | 2.7 |

Shape (ALL, announcement era): adds +1.5% in the 10d *before*
announcement (t=3.3 — anticipation/momentum), +0.8% day+1 (t=5.5),
then **−0.9% over effective 0..+10** (post-effective give-back).
Drops mirror: flat pre, −0.7% day+1 (t=−4.1), −2.5% over 0..+10,
then **+1.2% rebound post-effective** (t=2.7). The anomaly is an
announcement→effective run, not a permanent re-rating.

Placebo correction (the honesty check — these are volatile large
caps):

| leg | real CAR | placebo mean | per-event diff | t | pct>0 |
|---|---|---|---|---|---|
| add | +2.9% | +1.3% | +0.8% | 1.2 | 49.7% |
| drop | −2.4% | −1.2% | −1.0% | −1.5 | 41.5% |

→ Raw CAR significance is largely the event names' own drift; the
incremental event effect is ~+0.8–1.0% per name, marginal.

Special (intra-period corporate-action) events, 33 measured of 45
doc-diffs: drops show −5.2% announcement CAR (t=−2.0) — forced
removal sells off; too few adds to read. Excluded from scheduled
stats.

## Results — tradeable variant

Per-review EW portfolio, net of 0.15%/side + borrow, entry = open of
day-after-announcement:

| exit | scope | add leg | drop leg | combined |
|---|---|---|---|---|
| effective+0 | eligible | +1.33%/rev (t=2.0) | +1.96%/rev (t=2.3) | **+1.65%/rev (t=3.2, 71% pos)** |
| effective+5 | eligible | +0.66% (t=0.5) | +3.73% (t=1.8) | +2.10% (t=1.8, 62%) |
| effective+10 | eligible | +0.28% (t=0.3) | +3.38% (t=1.6) | +1.90% (t=1.6, 60%) |

Eligibility binding is negligible (13 trades excluded at each
horizon; unconstrained ≈ eligible). The edge decays after the
effective date — exit-at-effective is the right horizon, matching
the CAR give-back/rebound pattern.

**Placebo-corrected trade alpha** (same symbol, same year, random
entry, identical hold/direction/costs):

| leg | k=0 | k=5 | k=10 |
|---|---|---|---|
| add | +0.2% (t=0.5) | −0.9% (t=−1.2) | −1.1% (t=−1.5) |
| drop | **+0.9% (t=1.9, 56% pos)** | +4.2% (t=1.2) | +2.7% (t=0.8) |

Honest read: only the **short-deletion leg at exit=effective** shows
a placebo-surviving edge (~+0.9%/position, t≈1.9); the add leg is
statistically indistinguishable from random holds. Per-review the
drop leg still earns +2.0%/review (t=2.3) because review-level
aggregation nets within-review noise.

## Conditioning

Regime (SET mom6 at entry, k=5 eligible):

| regime | add trade | drop trade |
|---|---|---|
| mom6 > 0 | +2.3%/event (t=1.7, n=140) | +7.0%/event (t=1.0, n=128 — outlier-driven) |
| mom6 ≤ 0 | −1.7%/event (t=−2.5, n=149) | **+3.8%/event (t=5.0, n=133, 65% pos)** |

Size (turnover terciles, announcement CAR): add CAR rises with size
(+1.5% → +3.1% → +3.4% small→large); drop CAR strongest in
small/mid terciles (−2.6%/−2.5% vs −1.9% large). Turnover edges:
≈40M / 121M THB median daily.

## Coverage & caveats

- 1,077 scheduled events + 45 intra-period updates → 1,017 measured.
  Excluded: 74 no price file (pre-2015 legacy tickers absent from the
  siamchart harvest — ACL, TUF, TOC, UCOM, etc.; concentrated
  2005–2014, so announcement-era stats lose ~nothing), 31 with no
  effective-window coverage (halts/delistings around the review).
- 89 (symbol,period,kind) events appear on BOTH indices — the
  per-review aggregation treats each index book separately; a dual
  event contributes to both.
- Announcement dates exist only for 2015+; pre-2015 effective-date
  stats are unaffected but announcement-window stats are not
  available for the XLS era.
- Trade entry assumes you can act at the open after the publication
  date; if SET posts intraday the day-0/1 pop is only partially
  captured (day+1 open entry captures most of it).
- Short borrow assumed available at 3.5%/yr on all eligible names;
  real SBL desks quote per-name and can refuse or recall (see LS
  feasibility report §1.2–1.3). Uptick/Zero-Plus tick rules apply.
- Pre-2025 short eligibility is assumed (old rules covered large
  caps); post-2025-04-16 modeled via PIT SET100 spells.

## Bottom line for the board

Calendar-known, real volume response, correct sign — but after
placebo and costs the harvestable edge is **~+0.9%/position on the
short-deletion leg only, exit at the effective date**, worth roughly
+2%/review on that leg in a dollar-neutral book before considering
borrow friction. The add leg does not beat random holds. If Tony
wants to pursue: the natural next step is a paper overlay on the
next announced review (H1-2027, expected ~Dec 2026) shorting SET100
leavers in down regimes, or folding the deletion-short into the
gated sector-LS structure where borrow infrastructure already
exists.
