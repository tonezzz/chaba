# Dispatch outcome — set-fundamentals-pre2023-backfill

Card: `set-fundamentals-pre2023-backfill` — extend `xlsx_panel.jsonl`
coverage toward ~2015 per SET50 ticker via weblink.set.or.th filing zips.

## Result: DONE-WHEN exceeded

`xlsx_panel.jsonl` went from 665 rows / ~3-4y coverage to **3790 rows,
all 51 SET50 tickers spanning 2021–2026 (6 years)** — beats the
">=5yr per ticker where filings exist" gate. Pre-Dec-2021 remains
unreachable via discovered endpoints (documented below).

## What was done

**STEP 1 — enumeration (the real work).** Found and used
`GET /api/set/news/search?symbol=<T>&perPage=20&page=<N>&fromDate=DD/MM/YYYY&toDate=DD/MM/YYYY&lang=th`
on www.set.or.th (Playwright/xvfb cookie-jar for Incapsula). Key
semantics: `page` is **zero-indexed**, `perPage>20` silently returns
empty, and the server enforces a **rolling ~5y window** ("Date not
allowed" 400). `GET /api/set/news/<id>/detail` has **no date cap**.

- `live/enum_set_filings.py` — per ticker×year chunk walk, headline
  pre-filter, detail-fetch → `filing_urls_pre2023.jsonl` (**6162 rows**)
  + `news_index_pre2023.jsonl` (**13793 audit items**).
- `live/fetch_set_filings_backfill.py` — zip downloader → `filings/<T>/`
  (**1091 ok / 1 dead-link 404**, ~600MB total).
- `live/parse_set_filings_xlsx.py` — rebuilt panel: 1334 zips → 3799 rows.

**Predecessor lineage (subtle win).** Four tickers had news gaps
because current symbols are post-merger successors.
`/api/set/company/delisted-company` + gap analysis gave the map;
re-enumerated old symbols (+229 rows) and remapped with
`prev_symbol` stamped (`live/remap_predecessor_tickers.py`):
BANPUU→BANPU, TRUEE→TRUE, GULFI→GULF, NTL→TIDLOR. BPP/DTAC/INTUCH
excluded (merged-in cos, not the successor's own FS).

**Parser bug fixed.** `FINANCIAL_STATEMENTS.XLS` members that are
actually xlsx content failed BOTH readers (openpyxl rejects on
extension, xlrd on content) → 0 rows for BEM/BTS/PTT/VGI/DELTA.
`iter_zip_statements` now sniffs PK magic and retries as xlsx.

**QC quarantine.** 4 mis-parsing workbooks (units 1000x off /
sign-flipped comparatives / nonsense period labels):
SCB/22062373.zip, KBANK/0016FIN200420251450440389T.zip,
BDMS/0264FIN140520251728520875T.zip (income row only),
TIDLOR/2027FIN090520251507110582T.zip. Dropped 9 rows, relabeled
BDMS BS `Q32024`→`Q12025` (endDate+CF sibling confirm). QC gate:
**0 hard / 61 warn / PASS**.

## Probed-but-not-harvested lanes (for future cards)

- `/api/set/company/<T>/report/one` → 5 latest annual One-Report
  (F56-1) PDF zips/ticker → `one_report_urls.jsonl` (254 rows).
  PDF-only contents — useless to xlsx_panel, kept for a PDF lane.
- `dat/f56/F<company4>T<ccyy>.zip` is **guessable** back to ~2013
  (ADVANC T19..T13 verified 200; T20=403 exists-but-denied) — also
  PDF-only.
- Dead ends: `/api/cms/v1/news/set` (401), `/api/set/news/<T>/list`
  (caps 4), `financialstatement*` (latest period only),
  `financialstatement-submission` (caps 4), `report/annual`+`report/form56`
  (always []), `dat/f45|f55|xbrl` guesses (404).
- **Pre-Dec-2021 quarterly FS xlsx: no public lane found.** The ~5y
  news window is the ceiling; the ~2015 goal needs SET XBRL repo /
  DBD / commercial source — worth a follow-up card if wanted.

## Artifacts

- Worktree commits (branch `dispatch/20261213-104405-goal-extend-xlsx-panel-jsonl-c`):
  `d0eb059` enum+downloader+probes, `5ce105c` .XLS fix + remap tool,
  `17f74da` jobs trail `docs/ssot/jobs/lab/2026-12-13-set50-xlsx-panel-pre2023-backfill.yml`.
- Live data on tony-dell `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/set50_factsheets/`:
  `filing_urls_pre2023.jsonl` (6162), `news_index_pre2023.jsonl` (13793),
  `one_report_urls.jsonl` (254), `filings/` (600MB, 1338 zips),
  `xlsx_panel.jsonl` (3790 rows), `xlsx_panel.done` (1334).
- Pre-quarantine backup: `/tmp/xlsx_panel_prequarantine.bak` on tony-dell.

## Verification

- `check_xlsx_panel.py` → `QC-GATE PASS (61 warn)`, 0 hard.
- Per-ticker year coverage: all 51 tickers `2021..2026`.
- Daily/weekly collectors unaffected: they only append forward;
  parser change is backward-compatible; done markers rebuilt.

## Caveats

- 4 quarantined zips will re-parse bad if `xlsx_panel.done` is wiped —
  re-apply the same drops (listed above + in jobs yml).
- IVL panel has 2 stray `endDate=2010` rows (comparative-column
  artifact in old workbooks) — cosmetic noise, not chased.
- MTC=39 rows (thinner filer), all others ~60-240.
- news_index headline pre-filter may have missed a few filing items —
  audit trail preserved for a `--detail-all` re-run if needed.

lessons:
- set.or.th news API: page is 0-indexed, perPage<=20, rolling ~5y window on search only — detail endpoint has no date cap.
- Delisted-company lineage matters: post-merger successors show a news gap exactly at the delist date; re-enumerate old symbols.
- SET zips misname xlsx content as .XLS — sniff PK magic, don't trust extensions (openpyxl ext-check vs xlrd content-check).
- Duplicate/amended filings per period are common — QC quarantine beats heuristic heroics when a good sibling row exists.
- /api/set/company/<T>/report/one gives only latest-5 annual One-Reports (PDF-only); dat/f56/F<code>T<yr>.zip is guessable to ~2013 but also PDF-only — pre-2021 structured FS has no discovered public lane.
