# Per-bank credit-detail harvest — MD&A PDF pipeline verdict

Card: `per-bank-credit-detail-harvest-segment-l-657a13` (follow-up to
`bank-pilot-2026-12-15`). Date: 2026-12-19.

Question: can the series that matter for the credit-channel test —
per-bank segment loan growth, NPL ratio/coverage/formation, guidance —
be harvested PIT-safe for BBL+KBANK x ~20 quarters, or is manual-seed
the only route?

## Pipeline that works

SET news API (`filing_urls_pre2023.jsonl`) carries two PDF families per
quarterly filing:

- **F45** (สรุปผลการดำเนินงาน) — headline profit/EPS only. **Dead end**
  for every target series; confirmed by text inspection of all 80
  downloaded PDFs.
- **MD&A** (คำอธิบายและการวิเคราะห์ของฝ่ายจัดการ) — contains the
  'อัตราส่วนทางการเงิน' ratio table (NPL/coverage/stage ratios), the
  'จาแนกตามประเภทธุรกิจ' sector loan table (BBL), and the
  'เงินให้สินเชื่อแยกตามกลุ่มธุรกิจลูกค้า' business/retail split
  (KBANK). **This is the harvest source.**

Fetch: `live/fetch_set_f45_pdfs.py` (Playwright cookie-jar; direct
curl gets Incapsula 403). Convert: `pdftotext -layout`. Parse:
`live/bank_mda_panel.py` — Thai-skeleton label matching (combining
marks stripped, ำ→า, whitespace removed), anchored table blocks,
footnote refs stripped. Quarter derived from filing month
(Feb→Q4, May→Q1, Aug→Q2, Nov→Q3) — PIT-safe via news-item
`filing_date`. KBANK files two PDFs per filing (cover letter + report);
largest text wins.

## Harvested panel — `bank-mda-panel-2026-12-19.csv`

40 rows (BBL+KBANK x 20 quarters, 2021Q4–2026Q3), **0 parse misses**,
every populated field 20/20:

| bank | series harvested | quarters |
|---|---|---|
| BBL | loans_total, 6-sector loan balances (prod/commerce, utilities/services, housing, real-estate/construction, agri/mining, other — sums to total within rounding), npl_gross, npl_ratio, coverage_ratio | 20/20 |
| KBANK | stage2_ratio, stage23_ratio (SICR+impaired combined), npl_ratio, coverage_ratio, biz_loans, retail_loans (+prior-year comparatives) | 20/20 |

Spot checks: BBL 2026Q3 sector rows match the filing text exactly
(769,327 / 461,816 / 296,767 / 219,414 / 85,717 / 859,820 = 2,692,861);
KBANK 2025Q2 coverage 162.77 and NPL 3.18 match the MD&A narrative.
Values are plausible throughout (BBL NPL 2.7–3.5%, coverage 225–334%;
KBANK NPL 3.0–3.8%, coverage 144–178%).

## Per-series verdict (extends bank-pilot feasibility table)

| series | verdict | evidence |
|---|---|---|
| NPL ratio + coverage ratio (per bank) | **scrapable** | MD&A ratio table; 20/20 both banks |
| NPL gross (BBL) | **scrapable** | absolute column in same table |
| NPL gross (KBANK) | dead-end via MD&A | ratio table is %-only; gross needs NOTES.DOC |
| Stage 2 / Stage 2+3 ratios (KBANK) | **scrapable** (bonus) | same table; BBL does not publish stage split in MD&A |
| Segment loan growth — BBL sector-by-type | **scrapable** | 6 sectors x 20q; coarse (no SME/mortgage/hire-purchase split) |
| Segment loan growth — KBANK | **scrapable but coarse** | only business/retail split; no finer segments in MD&A |
| Segment loan growth — corp/SME/mortgage/hire-purchase granularity | **manual-seed** | lives in NOTES.DOC (binary .DOC→docx conversion proven via LibreOffice for all 71 notes files, `live/bank_notes_extract.py`, but table extraction not completed) or analyst decks |
| NPL formation (flow, dECL rollforward) | **manual-seed** | MD&A carries stocks/ratios only; formation is a notes-section rollforward |
| Stated loan-growth guidance | **manual-seed** | narrative text in MD&A/decks, no structured table; v0 = hand-seeded CSV |

## Caveats

- Thai `pdftotext` output has mangled glyph spacing ("สาหรับ" for
  "สำหรับ"); matching relies on skeleton normalization, which is
  brittle to bank template changes — `misses:` counter in the script
  output is the drift alarm.
- Footnote numbering shifts year-over-year (e.g. KBANK `ต่อเงินให้
  สินเชื่อ4)` vs `5)`); parser never keys on footnote digits.
- KBANK FY filings use a 3-column ratio table with `-` deltas (2
  numbers/row) vs 5-column interims — handled.
- BBL sector table labels have been stable 2021–2026; a template
  change would silently drop fields (guarded by None + misses count).
- Raw artifacts (80 MD&A + 80 F45 PDFs, .txt conversions, notes_docx)
  live on tony-dell under `data/set50_factsheets/` — not committed
  (data/ is gitignored); re-fetch via the two live/ scripts.

## Reproduce

```
# on tony-dell, from experiments/gold-thb-usd-causality/
python3 live/fetch_set_f45_pdfs.py --tickers BBL,KBANK   # MD&A+F45 PDFs
for f in data/set50_factsheets/mda_pdfs/*/*.pdf; do pdftotext -layout "$f" "${f%.pdf}.txt"; done
python3 live/bank_mda_panel.py --out data/set50_factsheets/mda_credit_panel.csv
```
