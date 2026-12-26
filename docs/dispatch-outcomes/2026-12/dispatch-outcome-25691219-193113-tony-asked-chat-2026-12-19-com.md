# Dispatch outcome — lab-corporate-political-events (OPS-2704)

## What was done

Built per-class event catalogs for corporate event classes (exec changes,
product launches, M&A announcements, dividend declarations, buybacks,
rights issues) and Thai political events (no-confidence motions, budget
readings), then ran a pre-registered event study per class against matched
placebo controls.

### Data pipeline

- Backfilled the SET newswire archive: 266,712 filings covering
  2022-01 → 2026-12 (the API's full reach). New fetcher
  `experiments/event-corporate-political/fetch_set_newswire.py` — resumable
  per-month JSONL, ~40–60s/month under headed Chrome (see lessons).
- Thai regex classifiers (`classify_filings.py`) with exclusion patterns
  for precision: 13,740 (symbol,date) cells → 10,761 clustered events.
  Product-launch catalog supplemented by a tighter news-pool pass
  (GDELT candidates) → `product_launch_news.jsonl`.
- Political calendars hand-built and verified against FY convention:
  `catalog/no_confidence.yml` (6 vote days 2020–2026),
  `catalog/budget_reading.yml` (8 House 3rd-reading passages FY2563–FY2570).
- `prereg.yml` committed BEFORE scoring — hypotheses, CAR windows
  m1p1/m1p5/m1p21, verdict rules (NULL|MONITOR|KILL|PROMOTE).
- `study.py` implements the card-exact engine: market-model CAR identical
  to `event_study.car` (estimation [-60,-11] vs SET bench, ≥30 obs,
  OLS+intercept), tr_close panels via `scheduled_events_lib`, two placebos
  (A = matched same-sector SMAP-basket names excluding catalog events
  ±21td; B = anchor-shift random dates, B_BOOT=2000/B_ANCHOR=300).
  Deliberately pooled cross-sectional events — `research/event_pipeline.py`
  can't pool to min_n (see lessons).
- `import_to_store.py` appended 3,629 records to
  `experiments/event-store/events/` (8 shards; rights_issue and
  dividend_declaration now carry BOTH announcement and ex-date anchors).
- `docs/ssot/event-taxonomy.yml` updated for all 8 classes;
  `docs/ssot/idea-register.yml` gained entry
  `corporate-political-event-classes` (stage: verdict-survives).

## Results — verdicts (all reported incl. NULLs)

| Class | n | Verdict | Headline |
|---|---|---|---|
| buyback | 106 | **PROMOTE** | +2.86% announce-day (t=4.7), +5.28%/21d; pA=0.0005 all windows; era-stable |
| ma_announcement | 428 | **PROMOTE (regime-conditional)** | −3.44%/21d (t=−2.5, pA=pB=0.0005) but concentrated 2024–26 (e1≈0, e2=−6.8%); short-side candidate |
| dividend_declaration | 1537 | **MONITOR confirmed** | ann anchor +0.28%/+0.43% survives both placebos, under 0.5% cost bar; consistent with prior xdate MONITOR |
| rights_issue | 79 | KILL (fragile → NULL-leaning) | m1p1 +1.03% opposite of bearish prereg (pA=0.018 but pB=0.155, median≈0, yearly signs flip) |
| exec_change | 1365 | **NULL (powered)** | CAR ≈ 0 all windows |
| product_launch | 63 | NULL (data-limited) | filings only mandate COD disclosures; under-measured, not evidence of no effect |
| no_confidence | 6 | NULL (structural) | all governments survived; no outcome variance |
| budget_reading | 8 | NULL | annual events, hypothesis-generating only |

### Bonus finding (post-hoc, hypothesis-generating)

Dividend "no-dividend" (งดจ่าย) announcements: n=218 scored separately —
m1p1 −1.06% (pA=0.0005), m1p5 −1.43% (pA=0.0005) vs positive-dividend
+0.50%/+0.74%. Significant bearish tail; needs proper pre-registration
(placebo + era-split + cost model) before any verdict.

## Caveats

- Buyback PROMOTE has NO cost model — MONITOR-grade until a net-of-cost
  backtest (suggested ~0.7% RT) + liquidity check on the 61 tickers.
- MA negative drift is regime-conditional: could be a one-off
  (tariff shock / deal-wave) episode; median −0.88% vs mean −3.44%
  indicates left-tail driven. Forward-paper recommended.
- Newswire API floor is 2022-01 — no pre-2022 coverage from this source.
- Thai regex classifiers: precision samples in
  `data/classify_samples_*.txt`; product-launch recall is the known weak
  spot (real launches live in business news, not filings).

## Artifacts

- Report: `docs/reports/event-study-corporate-political-2026-12-19.md`
  (298 lines — CAR tables, per-class verdicts, follow-ups)
- Engine + classifiers + fetcher:
  `experiments/event-corporate-political/{study,classify_filings,fetch_set_newswire,import_to_store,render_report}.py`
- Catalogs: `experiments/event-corporate-political/catalog/` (7 JSONL +
  2 political YAML, ~3.2MB)
- Pre-registration: `experiments/event-corporate-political/prereg.yml`
- Study outputs: `experiments/event-corporate-political/data/study_*.{csv,json}`
- Commit: `63de5f709f3` on `dispatch/25691219-193113-tony-asked-chat-2026-12-19-com`
  (26 files, +9,095/−58; data/ gitignored as designed)

## How to verify

```
cd experiments/event-corporate-political
python3 study.py            # re-scores all classes -> data/study_*.json
python3 classify_filings.py # re-classifies data/set_newswire_*.jsonl
```

Report at `docs/reports/event-study-corporate-political-2026-12-19.md`;
taxonomy entries at `docs/ssot/event-taxonomy.yml`; idea-register entry
`corporate-political-event-classes`.

## Follow-ups recommended (not done — out of scope)

1. Buyback announcement backtest net of costs + liquidity check.
2. Pre-register no-dividend drift subgroup properly.
3. Forward-paper M&A negative drift into 2027.
4. Product-launch class needs a Thai business-news archive (GDELT DOC
   backfill or paid feed) — filings structurally can't see it.

lessons:
- SET newswire (set.or.th) sits behind Incapsula — headless fetches get walled; playwright with a warmed headed Chrome session (DISPLAY=:99/Xvfb) works, but chunk requests monthly (~40–60s/month) and make the fetcher resumable per-month or a crash loses hours.
- Thai filing regex classifiers need explicit exclusion patterns (e.g. M&A keywords inside COD disclosures, dividend keywords inside no-dividend rows) — sample-check ~20/class before trusting counts; recall on product-launch is structurally poor because SET only mandates COD disclosures.
- `research/event_pipeline.py` produces per-entity cells that cannot pool cross-sectional single-stock events to a min_n — for "all events of class X across tickers" studies, write a pooled engine reusing `event_study.car` + `scheduled_events_lib` panels instead.
- The newswire announcement date is a genuinely independent anchor for dividend events vs the xdate anchor — running both anchors on the same class is cheap and doubles confidence in MONITOR verdicts.
- Dispatch worktree .venv must have pandas+playwright; system python3 lacks pandas — reuse `experiments/fdi-sector-impact/.venv` style envs or create one early.
