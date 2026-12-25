# Dispatch outcome — ops-scheduled-events-alpha (OPS-2609)

**Session:** 20261218-215427-tony-directive-2026-12-15-many · **Host:** mn01
**Card:** `ops-scheduled-events-alpha` — Tony directive 2026-12-15:
find profitable predictable/scheduled events on SET, backed by
backtesting. Sibling of OPS-2558/OPS-2565; this card = KNOWN TIMING.

## What changed

**Commit `6281f8b2503`** on `dispatch/20261218-215427-...` — 10 files,
+1,714 lines:

- `docs/reports/ops-scheduled-events-alpha-2026-12-18.md` —
  consolidated verdict table + honest-caveat summary.
- `docs/reports/ops-scheduled-events-{index-reconstitution,
  calendar-effects,pead,dividend-exdate,bot-rate-drift}-2026-12-18.md`
  — per-anomaly deliverables (2 thin pointer files to sibling
  canonical reports, 3 full new studies).
- `experiments/fdi-sector-impact/research/scheduled_events_lib.py` —
  shared PIT-price loader + market-model CAR engine (same convention
  as `event_study.py`) + cluster-t/placebo helpers.
- `research/calendar_effects_scan.py`,
  `research/dividend_exdate_study.py`, `research/bot_rate_drift.py` —
  the three new event studies.

**Lab data (gitignored, copied from tony-dell per KNOWN_PITFALLS):**
`experiments/gold-thb-usd-causality/data/{set_pit_stocks,
set_pit_stocks_tr,set_yahoo_events,set_index_reviews}` (57M+68M+).
BOT policy-rate/decision XLSX scraped from bot.or.th →
`experiments/fdi-sector-impact/data/bot_policy_rate.xlsx`.
Venv `.venv-lab/` (pandas/numpy/scipy/pyyaml/openpyxl) — ignored.

## Findings (verdicts)

| anomaly | verdict | key number |
|---|---|---|
| 1 index reconstitution | WEAK, short-side only (sibling OPS-2624) | trade +1.65%/review t=3.2, placebo-alpha ~+0.6% |
| 2 calendar effects | MOSTLY NULL; Dec tax-loss spread survives | Dec L/W −1.59%/yr vs −0.49% other mo, t=−2.1, 15/21y |
| 3 PEAD | NULL tradeable (sibling OPS-0137) | announcement +2.5% real; post-entry reverses, no net edge |
| 4 dividend ex-date | REAL anomaly, thin margin | pre-ex +0.86%/10td placebo-clean t=−6.9; post-ex fade −0.9%/10td |
| 5 BOT rate drift | NULL / underpowered | n=14 changes; cut-day banks/utilities hints n=6 |

Only two things survive honestly: the **December tax-loss
cross-sectional tilt** (positioning input, not a trade — January
rebound failed) and the **dividend capture run-up/unwind** (real,
yield-scaled, *growing* post-2017, but ~+0.16%/event net of costs —
informs dividend-timing, not standalone).

## How to verify

- Reports: `docs/reports/ops-scheduled-events-*-2026-12-18.md`
- Re-run studies (needs the copied lab data + `.venv-lab`):
  `cd experiments/fdi-sector-impact && ../../.venv-lab/bin/python
  research/{calendar_effects_scan,dividend_exdate_study,
  bot_rate_drift}.py` — outputs land in `data/*_study.json|csv`.
- Sibling canonical reports cited inside each per-anomaly file.

## Notes for next time

- The dividend study's first pass produced misleading CARs because
  the standard window set includes the event day — ex-day-exclusive
  windows (`p1x`, `m5_1`) are required for run-up/drift hypotheses.
- BOT MPC direction labels were NOT in `event_classes.yml`; the
  official BOT policy-rate XLSX (linked from the policy-interest-rate
  page) has the full decision table — worth adding to the class def.

lessons:
- CAR window sets that include t0 contaminate pre/post-ex drift tests with the mechanical event-day move — define ex-exclusive windows up front.
- plac_<shift>_<window> column naming bit me once; keep event-loop dict order and report-lookup order identical.
- pandas Series positional access (s[i]) is label-based — convert calendars to DatetimeIndex before index math.
- set_pit_stocks copies cleanly over tailscale tar|ssh (~125M, ~1min); .venv-lab pip install pandas scipy pyyaml openpyxl suffices for the whole event-study stack.
