# VI mid-cap universe expansion — audit + eval (2026-12-14)

Card `vi-mid-cap-universe-expansion-score-flag-080f5f`. Question: does
the VI edge survive/extend into the mid-cap tier (SET liquidity ranks
~81-150), and what does it cost to cover it?

**Verdict: NO — the edge does not extend, and coverage was never the
constraint.** Yahoo fundamentals coverage for ranks 81-150 is good
(67/70 scored in the backtest). The score itself fails in the tier:
negative quintile spread at every horizon, gate picks return ~0%/qtr,
and expanding the replay universe 80→150 flips excess from **+19.7pp
to −10.3pp**.

## 1. Data-source audit

What the VI stack actually reads (all free, no SET factsheet/MDDB):

| Layer | Script | Source |
|---|---|---|
| Live scorecard | `vi-score.py` | Yahoo quoteSummary (crumb) + fundamentals-timeseries + chart bars |
| PIT backtest | `vi-backtest.py` | Yahoo fundamentals-timeseries (~5 FY annual, ~7Q) + chart API bars/divs |
| Forensic flags | `vi-flags.py` | SAME timeseries endpoint (annual+quarterly) + chart divs |
| Universe rank | `vi-score.thai_universe()` | siamchart `set-archive_EOD.zip` median daily turnover |

So flag coverage == fundamentals coverage == whatever Yahoo
timeseries serves. The TOA.BK/SYNTEC.BK "flags-not-computed" gap was
universe scope (`--thai 80`), not missing data — smoke test below.

## 2. Coverage audit — ranks 81-150 (the "next tier")

Probe = `vi-backtest.fetch_timeseries` per name (2 windows, all ~34
annual types), cached into `data/vi-backtest/timeseries/`.

- **70/70** names return annual timeseries data; **65** have ≥5/10
  key fields (NI, revenue, FCF, equity, debt, shares, OCF, capex, EBIT)
  at ≥3 FY depth; typical depth = full 5 FY.
- Backtest end-to-end: **67/70 produced scored obs**. Missing:
  `CIMBT.BK` (no Yahoo bars), `GLD.BK`/`TFFIF.BK` (ETF/fund — no
  statements). Weak-but-scored: `NTF` (2 FY), `TURBO` (1 FY most
  fields — recent listing), `BLA` (no debt series), `MRDIYT` (thin FCF).
- Core-80 for reference: 78/80 scored (`THCOM` no bars, `DIF` too few
  components — same as baseline).

### set_pit_stocks tail (deeper than rank 288)

Probed all 167 PIT-constituent symbols outside the top-288 turnover
ranking (`experiments/.../set_constituents_pit.csv`, 323 syms incl.
delisted): **77 have deep Yahoo coverage** (incl. delisted names —
ACE, ANAN, BIG, COM7 still serve history), **90 have nothing**.
Coverage dies somewhere around rank ~227-288; beyond that a harvest
(SET factsheets/XBRL or paid feed) would be needed — not justified by
this result.

### Flag layer smoke test

`vi-flags.py --symbols TOA.BK,BAY.BK,CREDIT.BK,PSL.BK,TTA.BK,STGT.BK`
→ 6/6 fetched, all 7 flags computed on 5y annual depth. CREDIT.BK
flagged (accruals_gap med, fcf_conversion HIGH −0.46, wc_drift med),
PSL/TTA/STGT earnings_volatility. Output:
`vi-flags-midcap-smoke-2026-12-14.{md,json}`. Extending flags to
mid-caps costs nothing — bump `--thai` or pass `--symbols`.

## 3. Phase 2 — expanded-universe backtest

`vi-backtest.py --thai 150 --no-us --scorer v1` (new `--no-us` flag;
US leg unchanged and irrelevant here) →
`vi-backtest-midcap150-2026-12-14.json`: 148 fetched, **2548 obs,
145 TH syms × 18 quarter-ends**. Obs split by liquidity rank:

| tier | obs | syms |
|---|---|---|
| core (rank ≤80) | 1378 | 78 |
| mid (rank 81-150) | 1170 | 67 |

### Quintile spread (rank-score, within-tier quintiles)

| tier | 3m spread | 6m | 12m | pooled ρ (3/6/12m) | hit% (3/6/12m) |
|---|---|---|---|---|---|
| core80 | +1.8% | +6.1% | +8.9% | .134/.150/.178 | 54/56/56 |
| mid70 | **−1.9%** | **−2.7%** | **−4.5%** | .048/.022/.075 | 45/43/45 |
| committed baseline (top-80, 12-13) | +1.7% | +4.9% | +8.6% | .126/.138/.166 | 55/54/57 |

Within mid-caps a higher VI score predicts *worse* returns — the
rank-based signal has no discriminating power in this tier.

### Universe drift (mean fwd return, all obs)

| tier | 3m | 6m | 12m |
|---|---|---|---|
| core80 | +1.90% | +3.68% | +3.47% |
| mid70 | +0.94% | +2.07% | **−1.15%** |

The mid-cap tier broadly *lost* money over 12m in this window — part
of why the pooled benchmark drops when it's included.

### Gate pass rate (absolute Phase-0 score + MOS, replay scorer)

| tier | gated obs share | mean score |
|---|---|---|
| core80 | 8.8% (121/1378) | 54.7 |
| mid70 | **9.1%** (106/1170) | **58.5** |

Mid-caps pass the absolute gate *more* often and score *higher* —
the absolute score is miscalibrated across size tiers (profitability
0.53 vs 0.43, balance-sheet 0.56 vs 0.44 component means; saturating
thresholds tuned on large caps flatter smaller asset bases).

### Rule-faithful replay (`vi-paper-replay.py`, 0.4% RT, quarterly)

| universe | total ret | bench | excess | CAGR | maxDD | gate-rule dates | mean n_gated |
|---|---|---|---|---|---|---|---|
| core80 (baseline-equivalent) | **+46.1%** | +26.4% | **+19.7pp** | +9.4% | −12.8% | 17/18 | 6.7 |
| all150 (expanded) | +6.7% | +17.1% | **−10.3pp** | +1.6% | −34.0% | 18/18 | 12.6 |
| mid70 only | −11.4% | +6.3% | **−17.6pp** | −2.7% | −48.1% | 12/18 | 5.9 |

The core80 replay **reproduces the committed 2026-12-13 baseline
exactly** (+46.1%/+26.4%/+19.7pp) — pipeline faithful. In the
expanded run mid-caps take 106/227 selection slots (~47%) across 20
distinct names; selected mid names averaged **−0.09%/qtr** vs **+3.61%**
for selected core names.

Outputs: `vi-replay-midcap-{core80,all150,mid70}-2026-12-14.{md,json}`.

## 4. Answer & cost

**Does the VI edge extend into ranks 81-150? No.** Both lenses agree:
the rank-score has negative spread there, and the absolute gate's
mid-cap picks are worthless. Expanding selection dilutes the book
from +19.7pp to −10.3pp excess.

**Cost to cover:** ~$0 marginal for ranks ≤~227 — the same free Yahoo
path already serves it (probe+fetch ≈ minutes, not dollars). The
binding constraint is *signal quality*, not data. Covering the PIT
tail beyond ~rank 288 would need a fundamentals harvest (SET
factsheets/XBRL or paid feed) — not justified while the score shows
no edge there.

**Recommendation:** keep scorecard/gate universe at ~top-80-100. If
mid-caps are revisited, first fix score calibration across size
tiers, then re-test. The flag layer can extend to mid-caps *today*
for free (`vi-flags.py --thai 150`) if forensic coverage is wanted
independent of selection — that closes the TOA.BK-class "not
checked" gap without touching the book.

## Caveats

- Single window (2022-06 → 2026-09); the mid tier's −1.15% mean 12m
  fwd return may be regime-specific — but the *negative quintile
  spread* is a score-quality result, not a market call.
- Survivorship bias unchanged (today's liquid names only); it
  flatters both tiers, so the relative verdict is robust, absolutes
  overstated.
- Same PIT approximations as the OPS-2308 replay (publication lag
  150d, adjclose fwd returns, current-snapshot owner fields).
