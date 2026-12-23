# Dispatch outcome — kasset-portfolio-settlement-watch (attempt 3, con01)

## Provenance

Attempt-2 (con01, 12:43) implemented the full spec and committed it on
`dispatch/20261222-124333-add-a-settlement-watch-layer-t` (c93a965b89f)
but its session ended before writing/committing its outcome doc and
before the branch could be swept. This session reviewed that commit
line-by-line, cherry-picked it onto current master as **6b6f1796d56**,
independently re-verified against live tony-dell data, and made one
small fix (awaiting_evidence rows now render oldest-first, matching the
jobs doc's "15 oldest" cap). The attempt-1 tony-omen failure was a
push-cred infra failure, not a code problem.

## What changed (4 files, +640/-12)

**`experiments/kasset-fund-recon/kasset-recon.py`** (+429)
- `settlement_watch()`: tracks every era-B `role=order` ack
  (buy/sell/switch, from 2024-01-01) from `order_date` to expected
  settle = order + fund T+n Thai business days (`SETTLE_LAG`,
  `WP_FOF_LAG`/`WP_FOF_LAG_NEW` T+6→T+5 for orders ≥ 2026-10-01,
  `THAI_HOLIDAYS` via `add_biz_days`).
- Three evidence passes flip orders to `settled`: (1) confirm-email
  match (units+NAV+amount), (2) STM redemption bank credit for sells,
  (3) monthly statement **net** unit-delta per (fund, statement
  month) — signed estimated leg units vs observed dUnits within
  30% / 2000-unit floor. Net-delta is required: same-month offsetting
  flows (WPB Oct-2025 +140k switch-in vs −103k redemption → du ≈ +37k)
  defeat per-sign checks.
- Statement-month rule: sells ~order month; switch legs at modeled
  settle month; buys order month only when order date == last
  business day (stricter than shared `_month_end_order` — empirical:
  2024-10-29, two biz days out, struck same month; 2024-12-31 and
  2025-06-30 struck next).
- Switch acks carrying `units` but no `amount` (Thai K PLUS format):
  exact out-leg units + amount estimated as units × order-date bid
  (`amount_est: true`).
- Emits `pending_settlements[]` (status pending|settled|
  awaiting_evidence, settled_date, evidence, settle_nav/units,
  days_remaining, txn_no, src_id) + `settlement_stats` into
  `kasset_summary.json`; report gains "-- settlement watch" section
  incl. observed-vs-modeled sell cash-lag table.

**`experiments/kasset-fund-recon/live/my_funds.py`** (+82)
- "In transit — orders awaiting settlement" section: pending rows
  first (soonest expected), awaiting_evidence capped at 15 oldest.
- "Money map" line: marked fund value + pending in-transit + bank
  cash from `cash_summary.json` (`totals.net_cash_thb`), with
  month-stale/overlap caveat.

**`experiments/kasset-fund-recon/harvest/kasset-harvest.py`** (+50)
- `parse_switch_ack` falls back to `RE_TH_SWITCH` for Thai-language
  K PLUS switch acks (first seen 2026-12-22 — previously silently
  dropped). Extracts วันที่ทำรายการ / เลขที่รายการ / out-in
  `กองทุน:` codes / `จำนวนหน่วย`.

**`docs/ssot/jobs/experiments/2026-12-22-kasset-settlement-watch.yml`**
- Trail doc: T+n rule, observed lag distribution, tracker design/limits.

## Result / verification (this session)

- `py_compile` clean on all three scripts.
- In-repo run (committed inputs, no pdf-index.db): 40 records,
  degrades cleanly to awaiting_evidence; emits the spec's example
  pair (2025-08-14 switch → expected 2025-08-18).
- **Full-fidelity run on tony-dell** vs live `~/bank-harvest` via
  `/tmp/kasset-verify-1306` scratch dir (symlinked inputs; outputs
  stayed out of live bank-harvest): **41 tracked, 36 settled,
  4 awaiting_evidence, 1 pending, in-transit ฿394,678**.
- **Real pending order end-to-end**: Tony's 2026-12-22
  K-WPBALANCED→K-FIXED-A switch (txn 016356122516CPW01249,
  39,042.2423 units — the entire WPB position) shows
  `status: pending`, `expected_settle: 2026-12-29` (WP T+5 leg
  governs; modeled settle_out 12-29 / settle_in 12-24),
  `days_remaining: +5`, `amount_est: true` ฿394,678.
- **Harvest parser verified on the real email body** (fetched via
  hotmail-graph on tony-dell): `_parse_switch_ack_th` reproduces the
  live jsonl record field-for-field — next Sunday's
  kasset-trade-harvest re-parse dedups cleanly via merge_existing.
- `my_funds.render()` against the live summary (in-process, NOT
  posted — lesson from attempt-2's scratch-dir incident): In-transit
  table shows the pending row +5 biz days and 4 awaiting rows
  oldest-first; Money map `funds ฿652,420 + in-transit ฿394,678`.
  On live, `cash_summary.json` adds the bank leg
  (`totals.net_cash_thb` = ฿2,671,875 verified present).
- Backfill honesty: 36/41 auto-resolved; the 4 awaiting are genuine
  evidence gaps (two orders inside a fund's first statement snap —
  no baseline; two K-FIXED-A ฿1M buys where deltas show ~one buy's
  units — likely a failed order, correctly flagged not guessed).
- Observed lag distribution (14 STM-credited sells): model T+n exact
  or +1 biz day (T+0 money-market orders observe T+1; two T+2
  observations show T+3 bank slop; WP T+6→T+5 incl. the 23-Dec→5-Jan
  holiday straddle exact). Documented in report + jobs yml.

## spec_coverage

- item: "pending-settlement extraction in kasset-recon.py: parse
  role=order acks (buy/sell/switch, nums, date) + switch_in/switch_out
  confirms; compute expected settle per KAsset convention — measure
  observed lag empirically, document it; emit pending_settlements[]
  with {order_date, type, from_fund, to_fund, amount_thb,
  expected_settle, status}"
  status: done
  note: settlement_watch() + report lag table + jobs yml doc; schema
  carries all required fields plus evidence/settled_date/
  days_remaining/amount_est.
- item: "auto-resolve: order leaves pending when matching unit delta
  appears in next daily NAV mark (kasset-nav series) or statement
  snap — mark settled with actual settle date + NAV used"
  status: done
  note: daily kasset-nav CSVs carry fund-level nav/offer/bid only
  (no per-account units), so statement snaps are the unit-delta
  source — the spec's 'or statement snap' branch, plus confirm-email
  and STM bank-credit evidence. settled_date + settle_nav recorded.
- item: "my_funds.py render: 'In transit' section — pending table
  with days-remaining countdown + 'Money map' total line (fund
  values + in-transit + bank cash if available)"
  status: done
  note: verified render against live summary — pending row, +5
  biz-day countdown, Money map funds+in-transit+bank (bank leg
  present on live via cash_summary.json).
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
  parser gap fixed to make it visible — the ack is already in live
  kasset_trades.jsonl). Flip-to-settled is mechanically verified by
  36 historical resolutions but can't be shown live until ~2026-12-29
  settle + confirm/statement evidence lands.
- item: "optionally mirror to portfolio-pulse/TG later — keep scope
  to lesson page + summary JSON"
  status: not-done
  note: explicitly out of scope per spec; lesson page + JSON done.
- item: "constraints: stdlib only, no new secrets, raw personal data
  stays in ~/bank-harvest, no new timer (ride existing cadence)"
  status: done
  note: all stdlib; no secrets touched; live trades record lives only
  in ~/bank-harvest; rides kasset-my-page 30m timer + weekly
  kasset-trade-harvest — zero unit changes.

## How to verify

- After merge, tony-dell's exec checkout picks this up via
  chaba-repo-sync (≤15 min); next kasset-my-page run (30m) reposts
  Education:My-Funds-Portfolio with the In-transit section.
- `ssh tony-dell 'grep -A3 "2026-12-22" ~/bank-harvest/kasset_recon_report.txt'`
  → pending row, expected 2026-12-29 (after the synced code runs).
- `python3 -c 'import json; s=json.load(open("/home/tony/bank-harvest/kasset_summary.json")); print([r for r in s["pending_settlements"] if r["status"]=="pending"])'`
- Flip check: when the switch's confirm email lands (next weekly
  harvest Sun 05:30 at the latest) or the Dec statement snap shows
  the unit delta (~Jan), the record flips settled with settled_date
  + settle_nav.

## Follow-ups filed / noted

- **Harvest cadence gap** (card filed): kasset-trade-harvest runs
  weekly (Sun 05:30) — a fast-settling order's ack can arrive after
  settlement and never show pending. Bump to daily or add an
  incremental poll; that's a ssot.jobs.yml timer change = job card.
- **Thai buy/sell acks**: K PLUS switched switch-acks to Thai on
  2026-12; if buy/sell acks follow, `parse_order_ack` needs the same
  fallback treatment (watch next --search harvest failures).
- **Amount-less switch in era-B flow attribution**: `load_switches`
  requires `amount`, so this switch won't appear in
  switch_events/sw legs — when the Dec statement lands, WPB/FIXED-A
  residuals will flag "no-order-evidence" despite the ack existing.
  Deriving amount from units×NAV (as settlement_watch already does)
  would close it — small follow-up, not blocking.

## lessons:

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
  attempt-2 landed the full spec in one pass but died before its
  outcome doc — always write dispatch-outcome early, commit code
  first, doc second.
