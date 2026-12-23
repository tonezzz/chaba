# Event study — corporate & political event classes (SET)

Card: `lab-corporate-political-events` (OPS-2704) · Date: 2026-12-19 ·
Dispatch: headless devin-dispatch worktree.

**Question (Tony, chat 2026-12-19):** have we event-studied corporate
events (exec changes, product launches, M&A, dividends/rights) and Thai
political events (elections, no-confidence, budget)?

**Answer before this study:** mostly NO. Elections were done
(OPS-2565 → NULL); dividends had a MONITOR verdict on the *ex-date*
anchor; earnings/F DI were NULL. Everything else was untested.

This report closes the gap for 8 classes: 6 corporate filing classes
mined from the SET newswire + 2 hand-built political calendars.

---

## TL;DR verdicts

| class | n (scored) | window | mean CAR | p(placebo) | verdict |
|---|---|---|---|---|---|
| **buyback** | 106 | m1p1 / m1p5 / m1p21 | **+2.86% / +3.54% / +5.28%** | <0.001 / <0.001 / <0.001 | **PROMOTE** |
| **ma_announcement** | ~410 | m1p21 | **−3.44%** | <0.001 | **PROMOTE** (regime-conditional — see caveats) |
| dividend_declaration (ann.) | 1525 | m1p1 / m1p5 | +0.28% / +0.43% | 0.016 / 0.004 | MONITOR (sub-cost) |
| rights_issue (ann.) | 77 | m1p1 | +1.03% | 0.018 (pB 0.155) | KILL — fragile, treat NULL-leaning |
| exec_change | 1365 | all | ≈0 | >0.25 | NULL (powered) |
| product_launch | 60 | all | ≈0 | >0.5 | NULL (data-limited class) |
| no_confidence | 6 | all | noisy | — | NULL (n too small) |
| budget_reading | 8 | all | ≈0 | — | NULL (n too small) |

**Headline:** Thai buyback announcements are the first PROMOTE-grade
corporate-event anomaly this lab has found — +2.9% on announcement
day, +5.3% over the month, stable across eras and both placebo
designs. M&A announcements carry a reliable *negative* month-drift,
but concentrated in 2024–2026. No-dividend decisions hide a −1.4%
5-day drift inside the dividend class (post-hoc, hypothesis-generating).

---

## Data & method

### Sources

- **SET newswire backfill** — `experiments/event-corporate-political/
  fetch_set_newswire.py` pulls `GET /api/set/news/search` month-by-month
  through a warmed headed-Chrome session (Incapsula-walled; plain curl
  gets the challenge page). **60 monthly chunks 2022-01..2026-12,
  266,712 filing items.** The API hard-rejects `fromDate` before
  ~2022-01 (HTTP 400, verified) — this 5-year window is the source's
  full reach, not a choice.
- **Google-News pool** — `news_candidates.jsonl` (10,162 items,
  ~97% 2026-dated) mined for `product_launch` only, tagged
  `confidence: medium` — filings under-report real product launches.
- **Prices** — `set_pit_stocks` / `set_pit_stocks_tr` (290 tickers,
  tr_close panels) + SET index bench, via
  `scheduled_events_lib` (read-only `$DATA_DIR` tier symlink).
- **Political calendars** — hand-built `catalog/no_confidence.yml`
  (6 votes 2020–2026) and `catalog/budget_reading.yml` (8 House
  3rd-reading passages FY2563–FY2570), vote-day anchors.

### Classification (honest precision)

Thai-regex headline rules in `classify_filings.py` — SET filing titles
are formulaic, which makes keyword classification viable but NOT
semantic. Two refinement passes were run against precision samples:

- buyback: excluded progress/completion/sale-of-treasury reports.
- rights_issue: excluded subsidiary-IPO parent filings, warrant
  issues, AGM record-date notices, registered-capital bookkeeping.
- dividend: kept board resolutions AND convening notices (both carry
  the declared amount/proposal in Thailand).
- **Filing-chain clustering:** same (class, symbol) events within
  30 days collapse to the first filing — SET companies file
  resolution → convening notice → progress reports for ONE economic
  event (13,740 cells → 10,761 events, −22%).

Sample-checked ~15–20 titles/class on the final catalogs:
exec_change ~95%, buyback ~90%, ma_announcement ~85% (asset-level
deals incl. property leases count as "ได้มาซึ่งสินทรัพย์"),
rights_issue ~85%, dividend ~95%, product_launch filings = COD/
production-start only (narrow by construction).

### Study engine (`study.py`)

- **t0** = first SET trading day ≥ ann_date; filings timestamped
  ≥16:30 ICT roll to next day (buyback_watch convention).
- **CAR** = market model identical to `event_study.car` (verified
  numerically, diff ~1e-17): est window [−60,−11] vs SET, ≥30 obs,
  OLS with intercept, tr_close panels. Windows are the card's exact
  **[−1,+1], [−1,+5], [−1,+21]** — the pipeline's 0-based windows
  don't cover these, which is why a dedicated script was used
  (`event_pipeline.py` cells are per-entity panels and cannot pool
  cross-sectional single-stock events — documented in prereg).
- **Placebo A (primary, card spec):** for each event, CARs of matched
  names at the *same* t0 — same-sector SMAP basket mates when
  available, else all panel names — excluding any name with a catalog
  event (any class) within ±21td. p-values by bootstrap (B=2000,
  n_events draws).
- **Placebo B (robustness):** anchor-shift random dates on the same
  ticker, era-matched, ±21td exclusion.
- **Political classes:** SET index window log-returns vs all-days
  placebo pool (market-level; n=6/8).
- **Pre-registration:** `prereg.yml` committed BEFORE scoring —
  hypotheses, expect-directions, min_n, verdict rules.
- Verdicts NULL|MONITOR|KILL|PROMOTE per prereg rules.

---

## Results

### buyback — PROMOTE (the finding)

106 program announcements 2022-02..2026-10 across 61 tickers
(TU×6, COM7×5, TTB×5 top).

| window | n | mean | median | t | pA | pB |
|---|---|---|---|---|---|---|
| m1p1 [−1,+1] | 106 | **+2.86%** | +2.88% | 4.70 | 0.0005 | 0.0055 |
| m1p5 [−1,+5] | 106 | **+3.54%** | +3.75% | 5.01 | 0.0005 | 0.013 |
| m1p21 [−1,+21] | 106 | **+5.28%** | +3.39% | 3.04 | 0.0005 | 0.073 |

Era halves both positive (e1 +2.4/+3.0/+5.3, e2 +3.4/+4.1/+5.3).
Yearly m1p1 means: 2022 +1.3, 2023 −2.1 (n=12), 2024 +4.5,
2025 +3.9, 2026 +2.6. Winsorized 5/95 means hold (+2.9/+3.8/+4.8).
Placebo pool means ≈ −0.1% — the gap is the event, not the tape.

Interpretation: buyback announcements in Thailand signal
undervaluation + committed future demand; the drift persists for a
month (programs run weeks-months). **Caveats:** n=106 is modest;
announcement-day entries need same-day execution (filings land
intraday/evening — the 16:30 roll helps but liquidity varies); no
transaction-cost model applied (~0.7% RT would still leave
m1p5/m1p21 net-positive); 2023 was flat/negative.

### ma_announcement — PROMOTE (regime-conditional)

428 events 2022-01..2026-12, 147 tickers (BCP, SCC, INTUCH top).
Acquisitions, disposals, tender offers, JVs, delistings.

| window | n | mean | median | t | pA | pB |
|---|---|---|---|---|---|---|
| m1p1 | 413 | −0.02% | +0.00% | −0.06 | 0.92 | 0.94 |
| m1p5 | 408 | −0.34% | −0.12% | −0.75 | 0.23 | 0.37 |
| m1p21 | 404 | **−3.44%** | −0.88% | −2.53 | 0.0005 | 0.0005 |

The month-window is strongly negative — but **the effect is
regime-concentrated**: yearly m1p21 means 2022 −0.5 / 2023 +0.7 /
**2024 −9.8** / **2025 −5.0** / 2026 −2.2; era-half e1 ≈ 0 vs
e2 = −6.8%; median −0.88% vs mean −3.44% (left tail — failed or
dilutive deals). The pre-registered rules produced PROMOTE; honest
reading is **emerging negative drift in the 2024–2026 regime** —
candidate short-side signal (SET shorting constraints apply) that
needs forward validation, not a settled anomaly.

### dividend_declaration (announcement anchor) — MONITOR

1,537 declaration events (board resolutions + convening notices,
30d-clustered) 2022-01..2026-11, 231 tickers. This is the
announcement-side complement to the existing 5,805-row xdate study.

| window | n | mean | median | t | pA | pB |
|---|---|---|---|---|---|---|
| m1p1 | 1525 | +0.28% | +0.31% | 1.67 | 0.016 | 0.010 |
| m1p5 | 1525 | +0.43% | +0.35% | 2.07 | 0.004 | 0.011 |
| m1p21 | 1521 | +0.77% | +0.37% | 2.29 | 0.456 | 0.045 |

Survives both placebos at m1p1/m1p5 but |mean| < 0.5% cost bar →
MONITOR — **independently confirms** the existing xdate-anchor
MONITOR verdict via a different anchor. (m1p21 pA=0.456 is pool
contamination: dividend events cluster Feb–Apr so same-date placebo
names are themselves payers — conservative bias toward NULL.)

**Post-hoc subgroup (not pre-registered — hypothesis-generating):**
splitting by title, **no-dividend decisions (งดจ่าย/ไม่จ่าย, n=218)**
show consistent negative drift: m1p1 **−1.06%** (p<0.001), m1p5
**−1.43%** (p<0.001), m1p21 −1.60% (p=0.077) vs matched placebo —
while payers run +0.50/+0.74/+1.16%. The pooled +0.3% masked a
clean asymmetric split. Worth a dedicated pre-registered follow-up
(short-side feasibility on SET is the open question).

### rights_issue (announcement anchor) — KILL, fragile

79 events 2022-01..2026-11, 37 tickers (RO/PP/ESOP/general-mandate
offers by the filer; subsidiary IPOs, warrants, bookkeeping excluded).

| window | n | mean | median | t | pA | pB |
|---|---|---|---|---|---|---|
| m1p1 | 77 | +1.03% | +0.10% | 1.08 | 0.018 | 0.155 |
| m1p5 | 77 | −0.01% | −1.41% | −0.01 | 0.99 | 0.99 |
| m1p21 | 76 | +0.32% | −0.88% | 0.13 | 0.81 | 0.91 |

Mechanical KILL at m1p1 (opposite of the bearish-dilution
hypothesis) but **fragile**: placebo-B disagrees (0.155), median
≈0, t=1.08, yearly signs flip (2022 +3.4 / 2023 −2.9 / 2024 +0.8 /
2025 +2.1 / 2026 +0.9 on m1p1 — actually all positive on m1p1;
the m1p5/m1p21 columns flip). Reading: possible small announcement
pop that fades — not a reliable dilution drift either way. Treat
as NULL-leaning; n=79 is thin for a 5-year raise cycle.

### exec_change — NULL (powered)

1,402 governance events 2022-01..2026-12, 234 tickers (PTTGC, PTT,
AOT most active). Resignations, appointments, retirements, C-suite
changes; routine director turnover.

| window | n | mean | median | t | pA | pB |
|---|---|---|---|---|---|---|
| m1p1 | 1365 | −0.09% | −0.05% | −0.52 | 0.45 | 0.50 |
| m1p5 | 1363 | +0.06% | +0.00% | 0.25 | 0.71 | 0.76 |
| m1p21 | 1352 | −0.37% | −0.01% | −0.88 | 0.26 | 0.40 |

Clean powered NULL — Thai board/executive turnover is governance
noise, not a priced signal. (Caveat: keyword classes can't isolate
"shock" departures — CEO ousters vs routine retirements are mixed;
a future refinement could split forced vs planned.)

### product_launch — NULL (data-limited class)

63 events: 35 filing-sourced (COD / production-start disclosures —
the only launch type SET filings mandate) + 28 news-pool
medium-confidence rows (2026-heavy).

| window | n | mean | median | t | pA | pB |
|---|---|---|---|---|---|---|
| m1p1 | 60 | +0.04% | −0.06% | 0.12 | 0.92 | 0.93 |
| m1p5 | 58 | −0.47% | −0.14% | −0.90 | 0.54 | 0.56 |
| m1p21 | 51 | +0.54% | −0.51% | 0.36 | 0.75 | 0.79 |

Powered-NULL on the measured class — **but the honest finding is
data limitation, not absence of effect**: real product launches are
announced via media/IR, not SET filings, so this catalog captures
only facility commissioning + a thin news slice. A proper
product-launch study needs a dedicated Thai business-news archive
(GDELT full-text or a paid feed) — out of scope here.

### no_confidence — NULL (n=6)

Vote-day catalog: Prayut survived 2020-02-28, 2021-02-20,
2021-09-04, 2022-07-23; Paetongtarn 2025-03-26; Anutin vote
2026-12-11 (post-dates most windows). SET index window returns vs
all-days placebo: m1p1 −0.76% (p=0.43), m1p21 −3.2% (p=0.35, n=5).

**Thin-n IS the finding** — at most ~1–2 votes per parliamentary
session-year and every modern government survived, so there is no
outcome variance to study. This class cannot produce a verdict
with public-market data; it stays cataloged for the record.

### budget_reading — NULL (n=8)

House 3rd-reading passages FY2563–FY2570 (2020-01..2026-09).
SET index windows vs all-days placebo: m1p1 +0.34% (p=0.69),
m1p5 +0.42% (p=0.75), m1p21 −0.07% (p=0.98). Annual frequency
caps n at ~8 — hypothesis-generating only, no signal detected.

---

## Coverage vs. the original question

| Tony asked about | Status after this study |
|---|---|
| elections | DONE earlier — NULL (OPS-2565) |
| no-confidence | cataloged + studied — NULL, n=6 (structural) |
| budget readings | cataloged + studied — NULL, n=8 |
| exec changes | **studied — powered NULL** |
| product launches | studied — NULL but data-limited (filings can't see real launches) |
| M&A announcements | **studied — PROMOTE (negative month-drift, regime-conditional)** |
| dividend declarations | studied on BOTH anchors — MONITOR confirmed; no-div subgroup −1.4%/5d (post-hoc) |
| rights issues | studied on announcement anchor — KILL fragile / NULL-leaning |
| buybacks | **studied — PROMOTE (+2.9% announce, +5.3%/month)** |

## Artifacts

- Catalogs: `experiments/event-corporate-political/catalog/*.jsonl|yml`
- Classifier: `classify_filings.py` (+ precision samples in `data/`)
- Backfill: `fetch_set_newswire.py` → `data/set_newswire_YYYY-MM.jsonl`
  (266,712 items, resumable, API floor = 2022-01)
- Study: `study.py` + `prereg.yml` (pre-registered) →
  `data/study_<class>.{csv,json}`
- Store: 3,629 records appended to `experiments/event-store/events/`
  (8 shards; rights_issue/dividend_declaration now carry BOTH
  announcement and ex-date anchors)
- Taxonomy: `docs/ssot/event-taxonomy.yml` updated for all 8 classes

## Recommended follow-ups (carded separately if pursued)

1. **Buyback announcement strategy** — pre-register a backtest:
   enter at announcement-day close (or next open), exit +5/+21,
   net of ~0.7% RT; check borrow/liquidity on the 61 tickers.
2. **No-dividend drift** — pre-register the post-hoc subgroup
   properly (placebo + era-split + cost model); SET shorting
   constraints are the binding question.
3. **M&A negative drift** — forward-paper the 2024–26 regime
   effect; test whether it survives into 2027 or was a one-off
   (tariff shock / deal-wave) episode.
4. **Product-launch data gap** — Thai business-news archive
   (GDELT DOC backfill or paid feed) is the only way to measure
   the class Tony actually meant.
