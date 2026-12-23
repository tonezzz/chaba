# Event batch: 4 cataloged-not-studied classes — pipeline verdicts

Card `lab-cataloged-events-batch` (OPS-2705 framework, Tony-approved
chat 2026-12-19). First full batch run of `research/event_pipeline.py`
over the four classes the coverage matrix flagged
`cataloged-not-studied`: **rights_issue**, **shareholder_meeting**,
**political_protest**, **political_event**.

Uniform spec per class: prereg (`research/prereg/<class>.yml`,
committed before scoring) → CAR windows **[-1,+1] / [-1,+5] / [-1,+21]**
(new `m1p1`/`m1p5`/`m1p21` keys added to `event_study.WINDOWS`) →
median-date era split → anchor-shift placebo (era-matched random
anchors minus exclusion zone) → verdict {NULL, MONITOR, KILL,
PROMOTE}, best cell wins.

## Verdict summary

| class | store n | asset / anchor | cells | class verdict | honest reading |
|---|---|---|---|---|---|
| rights_issue | 93 | pit_th / effective_date | 168 | **MONITOR** | effectively thin — see below |
| shareholder_meeting | 1582 | pit_th / effective_date | 726 | **NULL** (recorded) | mechanical PROMOTE discounted — see below |
| political_protest | 15 | series SET / ann_date | 3 | **NULL** | thin-n, adequately powered only at MONITOR grade |
| political_event | 24 | series SET / ann_date | 3 | **PROMOTE** (mechanical) | heavy caveats — see below |

Machine outputs (gitignored, regenerable):
`experiments/fdi-sector-impact/data/event_pipeline_<class>.{csv,json}`.

---

## rights_issue — MONITOR (underpowered hints only)

93 store events (rights_issue 42 / warrant 36 / subsidiary_rights 15,
deduped from 106 source rows), 57 tickers, effective_date anchor
(xdate only — declaration date not in source, PIT rule), tr_close
panels vs SET bench. 2 edge misses (future-dated XR beyond data).

**Power reality:** median 1 event/ticker, max 4 — *no* per-ticker cell
can reach `min_n=10`, so PROMOTE was unreachable by construction.
168 cells scored: 159 NULL, 9 MONITOR — all MONITOR cells are the
"underpowered-with-hint" lane (n=3–4, p≤0.20):

| cell | n | window mean | p_placebo |
|---|---|---|---|
| BWG m1p5 | 4 | −8.7% | 0.015 |
| BWG m1p21 | 4 | −16.6% | 0.055 |
| MBK m1p1 | 4 | −2.3% | 0.090 |
| MBK m1p21 | 4 | −4.6% | 0.189 |
| SCN m1p1 | 3 | −6.0% | 0.030 |
| SCN m1p5 | 3 | −5.8% | 0.119 |
| SOLAR m1p1 | 3 | −5.2% | 0.144 |
| SOLAR m1p5 | 3 | −11.0% | 0.114 |
| NEX m1p21 | 3 | +30.1% | 0.169 |

Direction note: 6 of 9 hints are **negative** drift — consistent with
the dilution hypothesis — but n≤4 each and cells are not independent
evidence. Verdict MONITOR = keep harvesting; the class needs either
more events per name or a pooled cross-sectional design the pipeline
does not yet support (candidate follow-on card).

## shareholder_meeting — NULL (mechanical PROMOTE discounted)

1,582 store events (kind=meeting), 244 tickers, effective_date
anchor, tr_close panels vs SET. 4 edge misses (future-dated
meetings), 2 entity misses. 726 cells scored; **119 powered**
(n≥8): 96 NULL, 19 MONITOR, **4 PROMOTE** — the pipeline's
best-cell class verdict fired PROMOTE (worst offender BPP m1p1
n=8 mean −1.89% p=0.035; also INTUCH m1p1/m1p5, SOLAR m1p5 — all
negative drift).

**Why the recorded verdict is NULL, not PROMOTE:**

- **Chance-level survivors.** 4 cells at p≤0.05 vs ~6 expected by
  chance across the 119 powered cells — the survivor count is
  *below* the false-positive expectation. Best-cell-wins over 726
  cells is anti-conservative by construction; the framework's own
  caveat applies.
- **Anchor contamination (the bigger problem).** 516/1,582 meeting
  xdates (32.6%) fall within ±7 days of a dividend XD for the same
  ticker — Thai AGMs routinely coincide with the dividend ex-date,
  and the corpaction feed records the same xdate under both
  classes. INTUCH is the clean proof: 5 of its 8 "meeting" dates
  are *literally its dividend XD dates*. The negative drift the
  cells detect is the already-studied dividend post-XD fade
  (`dividend_declaration`), re-measured under a second label —
  zero incremental information.
- **Powered and null.** With 119 adequately-powered cells and no
  survivor beyond chance+contamination, the honest class verdict
  is NULL: adequately powered, no reliable effect. Class closed
  unless a cleaner meeting-only anchor (notice date, not xdate)
  is ever harvested.

## political_protest — NULL (thin-n)

15 events (2006–2021), SET-index window returns, anchor_shift
placebo B=400. All three cells NULL:

| window | n | mean | t | p_placebo |
|---|---|---|---|---|
| m1p1 | 15 | −0.58% | −1.44 | 0.224 |
| m1p5 | 15 | −0.81% | −1.07 | 0.319 |
| m1p21 | 15 | +1.85% | +1.33 | 0.284 |

Thin-n=15 < 30 floor: this is an honestly-reported NULL at
MONITOR-grade power only. Crisis-clustered events (2006/2008/
2010/2013-14/2020-21) leave wide placebo exclusion zones, biasing
toward NULL (conservative). No actionable signal; class closed
unless the catalog grows materially.

## political_event — PROMOTE (mechanical — read the caveats)

24 events (2005–2026; election 7 / court_ruling 6 / crisis 5 /
pm_change 4 / coup 2), SET-index window returns.

| window | n | mean | t | p_placebo | verdict |
|---|---|---|---|---|---|
| m1p1 | 24 | +0.18% | +0.29 | 0.646 | NULL |
| m1p5 | 24 | +0.97% | +1.40 | 0.122 | MONITOR |
| m1p21 | 24 | **+3.71%** | +3.30 | **0.010** | PROMOTE |

Era-stable: e1 (2005–2015) +3.52% / e2 (2015–2026) +3.89%.

**Why this is a mechanical PROMOTE, not a strategy:**

- **Thin-n = 24** (< 30 floor) — coverage flags it thin-n.
- **Non-independent obs:** 5 event pairs <30 days apart with
  overlapping [-1,+21] windows (2014-05 triple, 2024-08 cluster,
  2025 cluster) — effective n is lower than 24.
- **Selection/era artifact is the leading explanation:** cataloged
  political events cluster near crisis bottoms and bull phases
  (2011, 2024–25 rallies). court_ruling alone averages +7.3%
  (n=6); crisis/ruling cohort +4.9% vs electoral cohort +2.3%.
  The signal is "SET drifted up after political turmoil" — you
  cannot know ex-ante which event lands in a bull phase, and the
  sign is not event-driven so much as regime-driven.
- **Consistency check:** `election-window-study-2026-12-19.md`
  found NULL on the pre-election pump/reversal hypothesis — no
  contradiction; that study tested a different stat (phased
  pre/post windows, elections only).
- **Tradability:** index-level drift needs ETF/futures
  implementation and a cost model; +3.7%/23td gross is large but
  the tradable subset is unproven.

**Recommended follow-on (not done here):** subtype-split rerun
(court_ruling vs electoral), cluster-dedup (collapse <30d pairs to
one event), and a tradability pass before any promotion claim.
Taxonomy records PROMOTE per the preregistered rule with these
caveats in the row notes.

## Framework notes

- New windows `m1p1`/`m1p5`/`m1p21` (-1,+1 / -1,+5 / -1,+21)
  added to `experiments/fdi-sector-impact/event_study.py`
  `WINDOWS` — additive; `event_study.run()`'s focus-window summary
  filter is unchanged, `pead_event_study`/`moc_trade_event_study`
  filter by their own window lists.
- political_* classes use `asset: series` on the SET index itself
  (`set_pit_stocks/SET.csv` close — no TR variant exists for index
  benchmarks; price return, same series for event and placebo).
- Data via `$DATA_DIR` mirror symlinks (worktree `data/` dirs are
  gitignored): `set_stocks`/`us_prices` under
  `experiments/fdi-sector-impact/data/`, `set_pit_stocks{,_tr}`
  under `experiments/gold-thb-usd-causality/data/`.
- rights_issue store n=93 vs taxonomy's prior 106 — dedupe on
  import; taxonomy `n_events` updated to the store count.
- `event_pipeline_shareholder_meeting.json` `verdict` field reads
  PROMOTE (mechanical best-cell); the taxonomy records NULL — the
  divergence is deliberate and documented above. Same convention
  check applies to any future best-cell survivor: count powered
  cells before believing a PROMOTE.
- Suggested follow-ons (not filed here — operator's call):
  (a) political_event subtype-split + cluster-dedup robustness
  pass; (b) pooled cross-sectional rights_issue design (pipeline
  lacks entity-pooling); (c) meeting-only anchor harvest
  (notice/booking date, not corpaction xdate) if governance
  drift is ever worth retesting.
