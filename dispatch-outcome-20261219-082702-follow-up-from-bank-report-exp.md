# Dispatch outcome — per-bank-credit-detail-harvest-segment-l-657a13 (attempt 2/2)

## What was done

Evaluated whether per-bank credit-detail series for BBL+KBANK can be
harvested PIT-safe from SET filings, extending the FIN-xlsx pilot
(`docs/reports/bank-pilot-2026-12-15`).

- **F45 PDFs: dead end.** Downloaded all 80 quarterly F45 PDFs
  (`live/fetch_set_f45_pdfs.py`, Playwright cookie-jar vs Incapsula);
  text is headline profit/EPS only — none of the target series.
- **MD&A PDFs: pipeline works.** The quarterly
  คำอธิบายและการวิเคราะห์ของฝ่ายจัดการ filings carry the ratio table
  (NPL/coverage/stage ratios), BBL's sector loan table, and KBANK's
  business/retail loan split. New parser
  `experiments/gold-thb-usd-causality/live/bank_mda_panel.py` does
  Thai-skeleton label matching over `pdftotext -layout` output;
  quarter derived from filing month (PIT-safe via news-item
  filing_date). KBANK publishes cover-letter + report per filing —
  largest text wins.
- **NOTES.DOC route:** `live/bank_notes_extract.py` unzips FIN
  archives and batch-converts binary .DOC notes to .docx via
  LibreOffice (all ~71 notes files converted on tony-dell); table
  extraction not completed — fine segment granularity stays
  manual-seed.

## Result

- **Harvested panel**: `docs/reports/bank-mda-panel-2026-12-19.csv` —
  40 rows (BBL+KBANK x 2021Q4–2026Q3), 0 parse misses, every populated
  field 20/20. BBL: loans_total + 6-sector balances (sums to total),
  npl_gross, npl_ratio, coverage_ratio. KBANK: stage2/stage23 ratios,
  npl_ratio, coverage_ratio, biz/retail loans (+prior-year).
- **Verdicts** (`docs/reports/bank-mda-panel-2026-12-19.{md,json}`):
  NPL ratio/coverage = scrapable; BBL sector loans = scrapable;
  KBANK biz/retail split = scrapable-but-coarse; corp/SME/mortgage/
  hire-purchase granularity, NPL formation flow, and stated guidance =
  manual-seed (NOTES.DOC/docx conversion proven, extraction unfinished).
- Spot-verified against filing text (BBL 2026Q3 sector rows exact;
  KBANK 2025Q2 coverage 162.77 / NPL 3.18 match narrative; BBL NPL
  gross/ratio footnote definitions confirmed as-filed).

## Files changed (commit ff2ee872f06)

- `docs/reports/bank-mda-panel-2026-12-19.{md,json,csv}`
- `experiments/gold-thb-usd-causality/live/bank_mda_panel.py` (new)
- `experiments/gold-thb-usd-causality/live/bank_notes_extract.py` (new)
- `experiments/gold-thb-usd-causality/live/fetch_set_f45_pdfs.py` (new)

Raw artifacts (PDFs, .txt, notes_docx) live on
tony-dell `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/set50_factsheets/`
— gitignored `data/`; re-fetch via the live/ scripts (commands in the
report's Reproduce section).

## How to verify

```
head docs/reports/bank-mda-panel-2026-12-19.csv   # 40 rows + header
python3 -c "import json;print(json.load(open('docs/reports/bank-mda-panel-2026-12-19.json'))['verdicts'])"
```

Card comms updated with outcome. Prior failure mode (no commits)
resolved — real deliverable committed on the dispatch branch.

lessons:
- SET F45 PDFs are summary-only (profit/EPS); the credit-detail tables live in the separate MD&A (ฝ่ายจัดการ) filing — check headline keywords before assuming a filing family has the data.
- Thai PDF tables need skeleton normalization (strip combining marks, ำ→า, whitespace) AND prev-line join: KBANK wraps ratio labels over 2 lines with numbers on the last line, and FY filings use 3-col tables where "-" deltas leave only 2 numbers per row.
- KBANK files two PDFs per quarterly filing (cover letter + report); pick largest pdftotext output per filing_date.
- pdftotext -layout on Incapsula-protected SET weblink needs the playwright cookie-jar fetcher; plain curl gets 403 HTML.
- data/ is gitignored in this repo — harvest artifacts belong in docs/reports/, raw downloads stay on the data host.
