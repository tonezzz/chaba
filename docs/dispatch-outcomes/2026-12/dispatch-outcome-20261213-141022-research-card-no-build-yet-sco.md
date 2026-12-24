# Dispatch outcome — vi-us-expansion research (2026-12-13, idc02)

## What was done

Continued the vi-us-expansion research card (spec items 2–6; earlier same-day
recon already covered TNS Global SPA structure, the POATANG=Krungthai
correction, and the KTX public market-data API recipe — all in card comms).

This pass:

1. **TNS Global fees (spec item 2):** retried reachability —
   `*.thanachartsec.com` TCP-timeout from idc02 AND via jina.ai's remote
   fetcher → genuine outage/block, not our network. Wayback has only the
   JS-shell homepage (2026-06-18, "9 countries", fee-table headers, FX table
   shell); fee data is API-rendered (`uat-gateway.thanachartsec.net`, also
   down) so exact commission/FX numbers are **unrecoverable until the site
   returns**. Documented as verify-later.
2. **KTX fee schedule:** Zendesk help API works (`/api/v2/help_center/...`)
   but the fee article only links to the SPA guide page; detailed schedule
   is auth-gated in-app. Marketing terms verified (no-min commission, free
   W-8BEN, free Krungthai NEXT funding, same-day USD, real-time FX).
3. **Alternatives (spec item 4):** verified from primary sources —
   IBKR (Lite $0 US / Pro $0.005/sh min $1 or tiered min $0.35; FX 0.20bp
   min $2 or AutoFX ~0.03%; fractional $1; Flex/API export), Trading212
   (commission-free US, FX +0.15%, TH supported under UK entity), Webull
   Securities (Thailand) (0.10% no-min US commission, 0.15% overnight,
   $1 fractional, 24h, SEC-TH entity, ttb Touch "My Wealth" live 2026-09),
   Phillip TH (50k THB min, 0.20–0.35% US), AASTOCKS (skipped).
4. **VI fit (spec item 5):** confirmed `vi-score.py`/`vi-backtest.py`
   already cover ~89 US large caps via Yahoo; `alphavantage` MCP is
   omen-scoped daily-bars supplement; `vi-paper.py` is TH-only by
   construction → US leg = universe flag + cost model + ledger sections,
   no broker needed until real capital. TNS Global settlement-email
   ingestion likely extends the proven settrade-email pattern.
5. **Output (spec item 6):** comparison table + recommendation written to
   `docs/reports/vi-us-expansion-research-2026-12-13.md`; jobs doc at
   `docs/ssot/jobs/trading/2026-12-13-vi-us-expansion-research.yml`;
   committed `4f8510d012c`; lesson filed `lesson-0d4c53e95ba8`
   ("us-equity-broker-rails-for-thai-residents"); two card comms posted
   (progress + final).

## Recommendation (short)

US data leg: no broker required — plumbing exists. Real capital: NEXT
INVEST/KTX primary (local convenience + advertised no-min terms), IBKR
secondary (cost-at-scale + only programmatic export), Webull TH best
fee challenger. TNS Global usable via acct 2039791 once fees verified.

## How to verify

- `git show 4f8510d012c` — report + jobs doc on the dispatch branch.
- `docs/reports/vi-us-expansion-research-2026-12-13.md` — full table,
  per-rail details, open items (§5).
- Card comms on `vi-us-expansion` (board-api) carry the same summary.
- Lesson: WP `Education:Us-Equity-Broker-Rails-For-Thai-Residents`.

## Blockers / notes

- TNS Global fee numbers remain unverified (site down); flagged in report,
  not guessed.
- No board request raised — research completed without needing Tony input;
  rail choice is explicitly deferred to "when real US capital is wanted".

lessons:
- thanachartsec.com-style full-domain TCP timeouts can be a real outage — confirm via an external fetcher (r.jina.ai) before declaring local network issues; even jina timed out here.
- JS-rendered SPA fee tables behind an API gateway leave no Wayback trail — archived HTML shows only the shell; plan for live-site or in-app reads, and record the gateway hostname from the JS bundle for later.
- Zendesk help centers expose `/api/v2/help_center/<lang>/articles/<id>.json` without auth — bypasses Cloudflare-gated HTML when jina fails.
- Thai broker marketing ("no minimum commission") needs the auth-gated app/guide PDF for real numbers; public pages confirm structure, not rates.
