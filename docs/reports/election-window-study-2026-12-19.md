# Election-window abnormal returns + political pump study (TH)

Card `ops-election-window-study` (OPS-2565), Tony idea 2026-12-15:
*"any stock politicians use to pump the money? how can we test this
and prove it with numbers?"*

**Verdict up front: no pump signature found.** Across 3 general
elections, 5 local elections, 11 political-crisis dates and 4 policy
announcements, neither the SET index nor any sector/size/political
basket shows a reliable pre-election run-up + post-election reversal.
All four pre-registered hypotheses come back **not supported** at the
small-n this sample allows. One secondary anomaly (small-cap
derating around political-crisis windows) is reported but flagged as
likely an era/size-drift confound, not event alpha.

## Artifacts

| what | where |
|---|---|
| Event catalog (25 dated events, confidence-flagged) | `experiments/election-window-study/catalog/elections.yml` |
| Political-exposure registry (14 names, extends OPS-2525 group registry) | `docs/ssot/trading/political-exposure.yaml` |
| Event-study harness (pre-registered hypotheses in docstring) | `experiments/election-window-study/event_study.py` |
| Machine results | `experiments/election-window-study/data/results.json` (gitignored, regenerable) |
| Data | SET index 1975→2026-12-17 + 292 stock daily panels, scp'd from tony-dell lab cache |

## Event catalog (what was tested)

- **General elections (n=3):** 2019-03-24, 2023-05-14, 2026-02-08
  (snap; same-day constitution referendum).
- **Local elections (n=5):** PAO 2020-12-20, municipal 2021-03-28,
  TAO 2021-11-28, Bangkok/Pattaya 2022-05-22, PAO by-elections
  2025-02-01.
- **Political crisis (n=11):** Srettha elected 2023-08-22; MFP
  dissolved 2024-08-07; Srettha removed 2024-08-14; Paetongtarn
  elected 2024-08-16; no-confidence survived 2025-03-26; Paetongtarn
  suspended 2025-07-03; dismissed 2025-08-29; Anutin approved
  2025-09-07; House dissolved 2025-12-12; results certified
  2026-03-04; no-confidence vote scheduled 2026-12-11 (only ~4 td of
  post-event data — catalog completeness, weak evidence).
- **Policy announcements (n=4):** EV3.5 effective 2024-01-01,
  digital-wallet launch 2024-04-10, cabinet approval 2024-04-25,
  "Khun Soo Rao Chuay" debt relief 2024-12-11.

## Method

Daily log returns, close-to-close (siamchart EOD archive — no adjusted
prices; dividends are small relative to 91-trading-day windows,
disclosed). Basket return = equal-weight mean of member log returns
(≥ half the members must trade that day). Excess return = basket − SET
index. Window statistic = sum of daily excess over trading-day
windows: phases PRE_A [-60,-31], PRE_B [-30,-11], PRE_C [-10,-1],
POST_A [0,+10], POST_B [+11,+30], FULL [-60,+30]. Event t0 = first
trading day ≥ event date (elections are Sundays → Monday t0).

Inference: placebo pool = all 91-td window starts containing no
catalog event within ±10 td (12,562 starts). Group statistic = mean
over the group's events; p-values from 2,000 bootstrap draws of
equal-size placebo groups. Two robustness layers: per-event placebo
percentiles, and **era-adjusted** values (event window minus the mean
of non-event windows within ±2y, falling back to same-calendar-year
pools where the dense 2024–26 crisis cluster blocks the ±2y pool).

Baskets: ALL (292 names), LARGE_SET100 (99), SMALL_EXSET100 (193),
POLITICAL_EXPO (13 registry names with panels), sectors CONS, CONMAT,
ENERG, PETRO, BANK, FIN, PROP, plus INDEX_RAW (absolute SET return).

## Results — pre-registered hypotheses

**H1 election premium — NOT SUPPORTED.** SET index FULL-window return
around general elections: mean +0.003 log over ~3 months (per-event
+0.052 / −0.122 / +0.079 for 2019/2023/2026), all-history percentile
0.43 — indistinguishable from any other 91-td window. Local
elections: −0.016, pctile 0.31. Crisis dates: +0.043 raw, pctile 0.66.
Policy dates: −0.048, pctile 0.19. No market-wide election effect in
either direction.

**H2 pump signature (pre-run-up → post reversal, amplified in
small-caps/political names) — NOT SUPPORTED.** Phase profile for
general elections (excess vs SET): ALL basket PRE_C −0.017, POST_A
−0.003, POST_B −0.032 — the only consistent pattern is *post*-election
small-cap weakness, not a pre-election pump. POLITICAL_EXPO is flat
(+0.016 general, −0.016 local, +0.004 crisis; era-adjusted where
computable ≈ +0.02–0.06, n≤3). SMALL_EXSET100 underperformed LARGE
around general elections (−0.096 vs −0.035) — the opposite of a
small-cap pump.

**H3 patronage sectors — NOT SUPPORTED.** CONS was the *worst*
basket around general elections (−0.149; 2023 and 2026 events both
negative, pctiles 0.048/0.149) — construction did not get pumped into
election day. BANK was mildly positive (+0.037 general, +0.102 local)
but inconsistent and within noise (p_two ≥ 0.15). ENERG/PETRO/PROP/FIN
all hover near zero or negative.

**H4 political-exposure basket beats peers — NOT SUPPORTED.** The 13
registry names (PTT, RATCH, KTB, BAM, THAI, AOT, CPALL, GULF, BJC, BCP,
BANPU, WHA, AMATA) show no abnormal election-window returns vs the
market or vs size-matched non-exposed names.

## Secondary finding (reported honestly, likely confounded)

The equal-weight ALL/SMALL baskets show *negative* excess returns in
[-60,+30] around the 11 political-crisis dates: ALL −0.096
(all-history pctile 0.001, bootstrap p_two = 0.001), SMALL −0.138
(pctile 0.000). Every crisis event's window is negative. **But** the
crisis dates cluster in 2024–2026, and an era-band diagnostic shows
the EW-vs-cap-weighted drift itself was −0.071 per 91 td in 2024–2026
vs −0.017 in 2000–2019 — small caps structurally derated vs the
cap-weighted index in that era regardless of events. Era-matched
pools are mostly blocked by the cluster density, so this cannot be
cleanly separated; treat as "small-cap risk-off during political
turmoil" hypothesis, not proven election effect. Cross-link:
OPS-2558 geopolitical-risk (political_tension) should test whether
these same windows light up there.

A weak positive for **local** elections (ALL +0.017, pctile 0.934,
p_two 0.135; era-adjusted +0.13 on n=3) is driven by the 2021
municipal/TAO windows and does not survive scrutiny — flagged as
hypothesis-generating only; next PAO cycle (~2027+) adds observations.

## What this means for "politicians pumping stocks"

With 3 general elections in a 51-year index history, the honest answer
is: **the data cannot prove or disprove it at index/sector level.**
What would raise power:

1. **Name-level, not basket-level.** The plausible pump mechanism is
   a handful of connected small-caps, invisible in 292-name EW
   baskets. The political-exposure registry (14 seeds) is the right
   substrate — extend it toward ~50 names with EC donation filings +
   board cross-membership, then run per-name event studies pooling
   across event types.
2. **Finer windows.** [-60,+30] is coarse; the hypothesized signature
   is [-20,-1] run-up + [+1,+10] reversal. Phase data already hints
   POST_B weakness after general elections.
3. **More events.** Each future election/no-confidence adds an
   observation; the catalog is structured to append.
4. **Control for the size drift.** Any rerun should use
   era-matched or size-decile-matched placebos — the 2024–26
   EW-vs-cap-weight divergence will otherwise masquerade as signal.

## Caveats

- n=3 general elections; all inference is hypothesis-generating.
- Close-to-close unadjusted returns; no total-return adjustment.
- Siamchart archive coverage: panels require ≥100 rows; early history
  thin for many names (placebo pool auto-drops NaN windows).
- Political links in `political-exposure.yaml` are press-reported
  associations (confidence-flagged), not verified donation filings.
- The 2026-12-11 no-confidence vote has ~4 td post-event data — its
  window is truncated; do not read into it.
