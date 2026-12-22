# Dispatch outcome — kasset-portfolio-settlement-watch (attempt 2)

## What changed

**`experiments/kasset-fund-recon/kasset-recon.py`** (+429 lines)
- New `settlement_watch()`: tracks every era-B `role=order` ack
  (buy/sell/switch, from 2024-01-01) from `order_date` to expected
  settle = order + fund T+n Thai business days (`SETTLE_LAG`,
  `WP_FOF_LAG`/`WP_FOF_LAG_NEW` T+6→T+5 for orders ≥ 2026-10-01,
  `THAI_HOLIDAYS`).
- Auto-resolve passes: (1) confirm-email match (units+NAV+amount),
  (2) STM redemption bank credits for sells, (3) monthly statement
  **net** unit-delta per (fund, statement month) — signed estimated
  leg units vs observed dUnits within 30% / 2000-unit floor.
  Net-delta (not per-sign) is required: same-month offsetting flows
  (WPB Oct-2025 +140k switch-in vs −103k redemption → du ≈ +37k)
  defeat per-sign checks.
- Statement-month rule: sells ~order month; switch legs at modeled
  settle month; buys order month unless order date == last business
  day (stricter than shared `_month_end_order` — empirically only
  true month-end orders straddle: 2024-12-31, 2025-06-30 struck
  next month; 2024-10-29 struck same month).
- Switch acks with `units` but no `amount` (Thai K PLUS format):
  exact out-leg units + amount estimated as units × order-date bid
  (`amount_est: true` flag on the record).
- Emits `pending_settlements[]` (status pending|settled|
  awaiting_evidence, settled_date, evidence, settle_nav/units,
  days_remaining, txn_no, src_id) + `settlement_stats` into
  `kasset_summary.json`; new "-- settlement watch" report section
  incl. observed-vs-modeled sell cash-lag table.

**`experiments/kasset-fund-recon/live/my_funds.py`** (+82)
- "In transit — orders awaiting settlement" section: pending rows
  first, awaiting capped at 15 oldest + overflow note.
- "Money map" line: marked fund value + pending in-transit + bank
  cash from `cash_summary.json` (omitted when absent), with
  month-stale/overlap caveat.

**`experiments/kasset-fund-recon/harvest/kasset-harvest.py`** (+50)
- `parse_switch_ack` falls back to `RE_TH_SWITCH` for Thai-language
  K PLUS switch acks (first seen 2026-12-22 — previously silently
  dropped). Extracts วันที่ทำรายการ / เลขที่รายการ / out-in
  `กองทุน:` codes / `จำนวนหน่วย`.

**`docs/ssot/jobs/experiments/2026-12-22-kasset-settlement-watch.yml`**
- Trail doc: T+n rule, observed lag distribution (14 sells: model
  exact or +1 biz day), tracker design/limits, backfill honesty.

## Result / verification

- In-repo run (committed inputs, no pdf-index.db): 40 records,
  degrades cleanly to awaiting_evidence.
- Full-fidelity run on tony-dell vs live `~/bank-harvest`: **41
  tracked, 36 settled, 4 awaiting_evidence, 1 pending**,
  in-transit ฿394,678.
- **Real pending order end-to-end**: Tony's 2026-12-22
  K-WPBALANCED→K-FIXED-A switch ack (txn 016356122516CPW01249,
  39,042.2423 units — the entire WPB position) was found in Hotmail
  via a manual `kasset-harvest.py --search` run, parsed with the new
  Thai parser, and appended to live `kasset_trades.jsonl` in merge
  format (the Sunday timer would have produced the identical row;
  merge dedup prevents doubles). Recon shows it **pending**,
  expected_settle **2026-12-29** (WP T+5 leg governs; the ack prices
  the in-leg 30/12), +5 biz days, est ฿394,678. `my_funds.render()`
  against the live summary shows the pending row + Money map line.
- Backfill honesty: 36/41 auto-resolved across confirm /
  bank-credit / statement evidence; the 4 awaiting are genuine
  evidence gaps (two orders inside a fund's first statement snap —
  no baseline; two K-FIXED-A 1M buys where deltas show only ~one
  buy's units — likely a failed order, correctly flagged).
- Incident during testing: an early `my_funds.py` render test with
  a scratch BANK_HARVEST_DIR posted a degraded page to
  Education:My-Funds-Portfolio; restored immediately via the live
  checkout's my_funds.py (revid 3414). Lesson recorded below.

## spec_coverage

- item: "pending-settlement extraction in kasset-recon.py: parse
  role=order acks (buy/sell/switch) + compute expected settle per
  KAsset convention — measure observed lag empirically, document
  it; emit pending_settlements[] with {order_date, type,
  from_fund, to_fund, amount_thb, expected_settle, status}"
  status: done
  note: settlement_watch() + report lag table + jobs yml doc;
  schema carries all required fields plus evidence/settled_date/
  days_remaining.
- item: "auto-resolve: order leaves pending when matching unit
  delta appears in next daily NAV mark or statement snap — mark
  settled with actual settle date + NAV used"
  status: done
  note: implemented via confirm email + STM bank credit + monthly
  statement net unit-delta. Daily NAV csvs carry fund-level
  nav/offer/bid only (no per-account units), so statement snaps
  are the unit-delta source — the spec's 'or statement snap'
  branch. settled_date + settle_nav recorded per evidence type.
- item: "my_funds.py render: 'In transit' section — pending table
  with days-remaining countdown + 'Money map' total line (fund
  values + in-transit + bank cash if available)"
  status: done
  note: verified render against live summary — pending row, +5
  biz-day countdown, Money map funds+in-transit+bank.
- item: "backfill honesty: run once over history to show tracker
  would have caught past in-transit windows; document lag
  distribution"
  status: done
  note: 36/41 historical orders auto-resolved (each settled row's
  order→settled window is a would-have-flagged in-transit period);
  observed-vs-modeled lag table in report + jobs yml.
- item: "verify: after Tony's 2026-12-22 switch, once its order ack
  lands in harvest, report shows it pending with expected settle;
  when units appear, it flips settled"
  status: partial
  note: pending side fully demonstrated on the real ack (Thai
  parser gap fixed to make it visible). The flip-to-settled half
  is mechanically verified by 36 historical resolutions but can't
  be shown live until ~2026-12-29 settle + confirm/statement
  evidence lands (expected within days via weekly harvest or the
  Dec statement ~Jan).
- item: "optionally mirror to portfolio-pulse/TG later — keep
  scope to lesson page + summary JSON"
  status: not-done
  note: explicitly out of scope per spec; lesson page + JSON done.
- item: "constraints: stdlib only, no new secrets, raw personal
  data stays in ~/bank-harvest, no new timer (ride existing
  cadence)"
  status: done
  note: all stdlib; no secrets touched; live trades record lives
  only in ~/bank-harvest; rides kasset-my-page 30m timer + weekly
  kasset-trade-harvest — zero unit changes.

## How to verify

- `ssh tony-dell 'grep -A3 "2026-12-22" ~/bank-harvest/kasset_recon_report.txt'`
  → pending row, expected 2026-12-29.
- `python3 -c 'import json; s=json.load(open("/home/tony/bank-harvest/kasset_summary.json")); print([r for r in s["pending_settlements"] if r["status"]=="pending"])'`
- After merge, tony-dell's exec checkout picks this up via
  chaba-repo-sync (≤15 min); next kasset-my-page run (30m) reposts
  Education:My-Funds-Portfolio with the In-transit section.

lessons:
- NEVER run live/my_funds.py with a scratch BANK_HARVEST_DIR — it
  posts to the real lesson API; test render() in-process only.
- K PLUS switched to Thai-language switch acks (2026-12) — English
  subject, Thai body; buy/sell acks may follow, watch harvest
  failures after the next --search run.
- Statement unit-delta matching must NET same-month flows per
  (fund, month) — per-sign checks fail whenever a redemption and
  subscription coexist in one statement month.
- Month-end unit straddle boundary is the LAST business day only,
  not ~3 days — 2024-10-29 (two biz days out) struck the same
  month's snap.
- Dispatch attempt-1 failure was infra (exit=1, no commits);
  attempt-2 landed the full spec in one pass.
