# Dispatch outcome — market-report-research-ingest scope-1 (sender watchlist + fetch path recon)

## What was done

Scope-1 recon for kanban card `market-report-research-ingest` (KNB-2210):
broker research mail → market-report ingest. This session verified
everything verifiable from mn01 and produced the implementation
runbook; the mail leg itself requires Graph secrets that only exist
on tony_dell/idc03.

## Verified findings

- **PDF fetch path works.** `https://cdn.ttbwealth.co.th/research/T<yymmdd>-1.pdf`
  returns 200 `application/pdf` with a plain browser UA (Incapsula
  307-cookie bounce, no JS challenge). Fetched and text-extracted
  T261211-1.pdf (P.M. Strategy, Fri 2026-12-11) and T261204-1.pdf.
- **Enumeration works for back-catalog.** Strictly one report per
  trading day at `-1` suffix; weekday probes Dec-2026 → 200 on
  01,02,03,04,08,09,11; 404 on weekends, Constitution Day (Dec 10),
  future dates, and one anomaly (Dec 07). Nov-30 and Dec-2025-29 also
  200. `-2..-5` and D/R prefixes all 404.
- **Extraction is easy.** `pdftotext` yields SET level + change,
  bias call ("Selective" / "ซื้อ" GLOBAL), แนวรับ/แนวต้าน
  support/resistance, Most Active, futures levels, and named picks
  with calls + price targets — all the fields in the card spec.
- **Sink surface confirmed.** `ada-cms-pages` → `market-report`
  (en+th) is live in MDDB with the `<!-- market:auto -->` managed
  block pattern. Design: sibling script `scripts/ada/
  market-research-update.py` managing a second
  `<!-- market:research -->` block (independent schedule/host/failure
  domain from the 06:45 snapshot job).
- **Sender watchlist status** matches the card brief; the OPS-2211
  retention change (merged today, #352) files research mail to
  Archive/Finance/Investments after 7d — ingest must run daily or
  search mailbox-wide, not inbox-only.
- **Host:** tony_dell (has `hotmail-graph.env`, already runs all mail
  jobs); MDDB reachable over tailnet. Cadence ~14:45 ICT daily,
  self-skipping when no new sender mail.

## Not verified / open questions

- Mail-body → PDF URL regex leg (needs one live `mail-read` on
  tony_dell/idc03).
- "Daily Research" single-stock note PDF pattern (not under the T
  pattern; per-sender regex config will absorb it).
- Thanachartsec dormant reports — unknown CDN; dormant anyway.
- Side finding: the market-report snapshot block currently renders
  all-"unavailable" (trade-api/Yahoo failing on tony_omen) — separate
  issue, flagged on the card.

## Deliverables

- `docs/ssot/jobs/ops/2026-12-12-market-report-research-ingest-scope.yml`
  — full runbook: verified_state, sender_watchlist, fetch_path,
  extraction_verified, sink_design, cadence_host,
  implementation_checklist (6 steps), open_questions, lessons.
- Card comms posted with the summary.
- Commit `ba76ee75f6e` on `dispatch/20261212-174823-scope-1-sender-watchlist-resea`.

## How to verify

- `curl -A "Mozilla/5.0 ..." https://cdn.ttbwealth.co.th/research/T261211-1.pdf -o x.pdf && pdftotext x.pdf - | head`
- MDDB: `POST /v1/search {"collection":"ada-cms-pages","query":"","limit":500}` paged → key `market-report`.
- Next dispatch implements `scripts/ada/market-research-update.py` per the checklist, first live run on tony_dell.

lessons:
  - cdn.ttbwealth.co.th is behind Incapsula: browser UA + cookie jar fetches PDFs first try; no JS challenge observed.
  - P.M. Strategy enumeration is strictly T<yymmdd>-1.pdf one-per-trading-day; -2..-5 and other prefixes all 404.
  - OPS-2211 files research mail to Archive/Finance/Investments after 7d — ingest must not assume inbox-only.
  - market-report page can render all-"unavailable" while healthy-looking; verify-by-surface must check the specific block.
  - mn01 has no hotmail-graph.env — Graph-mail work must run on tony_dell or idc03.
