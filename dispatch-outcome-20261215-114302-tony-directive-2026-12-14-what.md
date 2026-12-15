# Dispatch outcome — bank-report-exploitation-pilot-credit-by-133cb4

Card: bank-report-exploitation-pilot-credit-by-133cb4 (KNB-2462)
Date: 2026-12-15, attempt 1 on tony-macbook (retry after 4 provider
rate-limit failures)

## What was done

**PHASE 0 — BOT credit-by-sector harvest (DONE)**

- Source: `app.bot.or.th/BTWS_STAT` ASP.NET WebForms portal — no auth,
  cookiejar session + `__VIEWSTATE`/`__EVENTVALIDATION` POSTs.
  Harvester: `experiments/gold-thb-usd-causality/live/bot_credit_harvest.py`.
- Harvested **70,878 rows** → `data/bot_credit_by_sector.csv` (gitignored
  per experiment convention; raw HTML cached in `data/bot_raw/`, ~300
  files — harvester regenerates both).
- Coverage:
  - Quarterly ISIC credit-by-business **2004Q1→2025Q2** (Rev.3 rids
    28/159 backfilled + Rev.4 rids 784/787) — merged in analysis.
  - Household-purpose credits quarterly 2012Q1→2025Q2 (rid 984).
  - NPL outstanding by sector quarterly 2013Q1→2025Q2 (rids 794/795/796).
  - Monthly private-sector loans 2011-01→2025-06 (rid 988, chunked).
  - Monthly ISIC Rev.4 detail 2024-07→2026-10 (rids 1015/1034 etc.).
  - Monthly credits by debtor type **2004-01→2025-06** (rid 160,
    From-only → 258 paced month-grind POSTs).
- Pitfalls found: server silently falls back to a ~6-period default
  when either range endpoint isn't a real period (fixed To=Q2/2025 for
  quarterly rids); new-gen monthly ISIC tables only cover 2024-07+
  (ISIC Rev.4 switch); aggressive scanning → HTTP 403 (paced at 1.4s).

**PHASE 1 — fundamental channel test (DONE)**

`research/bank_credit_channel.py` → `docs/reports/
bank-credit-channel-2026-12-15.{md,json}`. 84 quarterly tests
(12 credit series x followers, lags q+0/1/2 ≈ 0/3/6m) + 36 monthly
tests (rid-160 Individuals credits, lags 1-6m), OPS-2446-style
controls (partial out market + own momentum, Newey-West t, BH-FDR).

Verdict: **construction credit YoY leads construction sector +1q**
(partial r=+0.46, NW-t=3.1, FDR-significant) — the one confirmed
fundamental channel. **Real-estate/housing/land credit shows NO lead
over property_dev** — the OPS-2446 banks→property_dev price lead is
NOT confirmed by aggregate credit. total_loans growth is *negatively*
associated with bank-sector returns (pc=-0.32). Monthly: Individuals
credit weakly leads tourism (+0.15, p~0.04) and banks (-0.13).
Calibration proposal included in report: wire construction-credit YoY
as a watch metric for construction-sector verdicts; do NOT wire
real-estate credit as a property_dev trigger.

**PHASE 2 — per-bank pilot BBL+KBANK (DONE)**

`live/bank_fs_panel.py` harvests SET FIN xlsx filings →
`data/bank_fs_panel.csv`: **40 rows, 20/bank, 2021Q4→2026Q3, zero
misses**. `research/bank_pilot_test.py` → `docs/reports/
bank-pilot-2026-12-15.{md,json}`: 72 tests, 14 at p<0.05
(BBL credit_cost→banks +1q r=+0.56 p<0.001; BBL/KBANK nim_proxy→
property_dev +1-2q r≈-0.3..-0.4).

Feasibility verdict (in report): headline lines (loans, deposits,
NIM/credit-cost proxies, profit) **scrapable** PIT-safe; segment loan
growth, NPL ratio/formation, coverage, guidance **dead-end via FIN
zips** (live in NOTES.DOC/analyst PDFs) → follow-up card **OPS-2531**
filed for the PDF/manual-seed pipeline.

## Files changed

- `experiments/gold-thb-usd-causality/live/bot_credit_harvest.py` (new)
- `experiments/gold-thb-usd-causality/live/bank_fs_panel.py` (new)
- `experiments/gold-thb-usd-causality/research/bank_credit_channel.py` (new)
- `experiments/gold-thb-usd-causality/research/bank_pilot_test.py` (new)
- `docs/reports/bank-credit-channel-2026-12-15.{md,json}` (new)
- `docs/reports/bank-pilot-2026-12-15.{md,json}` (new)

Data CSVs + raw caches stay local under `data/` (gitignored; scripts
regenerate). No push, no deploy.

## How to verify

```
cd experiments/gold-thb-usd-causality
uv venv .venv && .venv/bin/pip install pandas numpy
.venv/bin/python live/bot_credit_harvest.py --grind   # ~15min paced
.venv/bin/python live/bank_fs_panel.py                # needs SET data
.venv/bin/python research/bank_credit_channel.py
.venv/bin/python research/bank_pilot_test.py
```

SET PIT data lives on tony-dell (`~/CascadeProjects/chaba/
experiments/gold-thb-usd-causality/data/`); bank_fs_panel reads the
local copy under `data/set50_factsheets/`.

lessons:
- BOT BTWS_STAT silently returns a ~6-period default view when a
  range endpoint isn't an existing period — always verify period
  count after each range POST.
- BOT rate-limits after ~50 aggressive requests (HTTP 403); pace at
  >=1.4s and cache raw HTML — files <50KB get refetched.
- New-gen monthly ISIC tables start 2024-07 only; quarterly ISIC
  Rev.3 (2004-2012) + Rev.4 (2013+) must be merged for full history.
- rid-160 is From-only: one period per POST, needs a ~258-iteration
  month grind with chained __VIEWSTATE.
- SET FIN zips contain headline FS sheets only — segment loans, NPL,
  coverage live in NOTES.DOC/PDFs (dead-end for structured harvest).
