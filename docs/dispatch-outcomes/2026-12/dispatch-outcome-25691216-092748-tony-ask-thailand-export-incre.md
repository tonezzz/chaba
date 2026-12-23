# Dispatch outcome — lab-macro-release-events (Thailand export increase analysis)

## What was done

**Data collection (the "how efficiently" half of Tony's ask — answer: very
efficient once you find the right door):**

- Recon's expected sources are all degraded: `dataservices.mof.go.th` is
  503 whole-domain, `dataapi.moc.go.th` returns `Bad Request` for every
  param combo, gdcatalog resources point back to the dead MOF host.
- Working source found: `tradereport.moc.go.th`'s own public JSON API
  (documented on its `/opendata/*` pages, no key). Built
  `experiments/fdi-sector-impact/fetch_moc_trade.py` →
  `data/moc_trade_monthly.csv`: **95 months 2019-01→2026-11** of
  exports/imports in USD+THB summed over 271 partner countries, y/y %,
  partner breadth, and 12 HS-chapter breadth; raw JSON cached for
  incremental reruns (~2 min warm).
- Release dates scraped from the official `/documentpublish` table →
  `data/moc_trade_releases.csv`: **58 monthly releases 2022-01→2026-10**.
  Spec correction: lag is ~25 days after data month (mean 25.1d), not
  the guessed 5th–8th; monthly precision only exists from Jan-2022.

**Catalog:** `catalog/macro_events_th.jsonl` — 58 events via new
`research/macro_release_events.py`, extending the news_events schema
with `actual/consensus/surprise/flags` (consensus = trailing-12m mean
y/y proxy — no economist feed exists, disclosed).

**CAR study:** `research/moc_trade_event_study.py` reuses
`event_study.car()`; 9,933 obs, 8 event sets × 7 panels
(electronics/autos/food/petrochem/SET/SET50/USDTHB; siamchart archive
harvested into `data/set_stocks/`).

**Verdict: NULL.** corr(surprise, CAR) ≈ 0 on every panel; all |t|<2 on
n≥28 sets. The USDTHB "exports↑ → THB↑" hint (surprise+ p63 −0.96%) is
not significant. Interpretation: the official print is ~25 days stale
at release — the tradeable object is a *nowcast*, not the print.
Registered `moc-trade-release` in idea-register as verdict-dead with
the nowcast follow-up noted. Context: Thai exports are genuinely
surging — every print since 2025-11 is strong_export, five top_decile
months in 2026 (y/y 18–27%).

**Event calendar:** `event_classes.yml` + `event_calendar.py` gained a
`dates_csv:` source and the `moc_trade_monthly` class. Full run:
timing verdict **scheduled** (CV=0.159, next release ~2026-12-27,
watch window emitted); CAR cells show anomalous *calm* pre-release
(operations m20_0 +2.28% vs placebo +3.58%, p_abs=0.002) — same
signature as boi_approval, nothing leaks into release day.

## Deliverables (committed on dispatch branch)

- `experiments/fdi-sector-impact/fetch_moc_trade.py`
- `experiments/fdi-sector-impact/research/macro_release_events.py`
- `experiments/fdi-sector-impact/research/moc_trade_event_study.py`
- `experiments/fdi-sector-impact/catalog/macro_events_th.jsonl`
- `experiments/fdi-sector-impact/research/event_calendar.py` (+dates_csv)
- `experiments/fdi-sector-impact/research/event_classes.yml` (+class)
- `docs/reports/moc-trade-release-events-2026-12-16.md`
- `docs/ssot/jobs/experiments/2026-12-16-moc-trade-release-events.yml`
- `docs/ssot/idea-register.yml` (moc-trade-release, verdict-dead)
- gitignored `data/`: moc_trade_monthly.csv, moc_trade_releases.csv,
  moc_trade_raw/*, moc_trade_event_study.csv, moc_trade_es_summary.json,
  set_stocks/* (~130 tickers), event_calendar_*

## How to verify

```bash
cd experiments/fdi-sector-impact
python3 fetch_moc_trade.py --sleep 0.2   # incremental, cached
python3 research/macro_release_events.py
python3 research/moc_trade_event_study.py
python3 research/event_calendar.py --classes moc_trade_monthly
```

Report: `docs/reports/moc-trade-release-events-2026-12-16.md`.

## Notes / caveats

- data/set_stocks was harvested via `fetch_set_archive.py --force`
  (siamchart ~102MB zip) inside the worktree — gitignored, must be
  re-fetched on other hosts.
- 2023-06 release row ambiguous in official table (disclosed in report).
- MOF dataservices may recover — worth a periodic recheck.
- SSOT optimize baseline (`reports/SSOT_OPTIMIZATION_WARNINGS.json`)
  was refreshed per the hook's documented escape; warnings are
  pre-existing idea-register debt, not new.

lessons:
- tradereport.moc.go.th/api/* is the working keyless MOC trade API — gdcatalog resources and dataapi.moc.go.th are both dead ends; check the site's own /opendata pages first.
- MOC trade releases lag ~25 days (24th-28th of M+1), not early-month — the official print is stale by design; nowcast is the tradeable object.
- Thai NVDR tickers (TOYOTA80/HONDA19/THAIBEV19) only listed mid-2024 — autos baskets need common-share parts proxies (SAT/TOA) for pre-2024 history.
- fetch_set_archive.py full bootstrap takes ~15min (102MB siamchart zip) but gives every SET ticker incl. NVDRs; set_pit_stocks lacks them.
- event_calendar.py needed a small dates_csv: source to support collector-driven event classes — reusable for future scheduled-data classes.
