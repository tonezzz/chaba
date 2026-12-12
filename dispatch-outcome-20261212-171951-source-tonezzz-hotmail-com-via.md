# Dispatch outcome — ylg-email-gold-position-sync (OPS-2201)

Card: `ylg-email-gold-position-sync` — source YLG Gold Wallet mail
(tonezzz@hotmail.com via scripts/hotmail-graph.py) into
`~/gold-eval/gold_position.json` on tony-dell.

## What was built

`experiments/gold-thb-usd-causality/live/ylg_email_sync.py` (~800 lines,
stdlib only; imports repo `scripts/hotmail-graph.py` for Graph OAuth2,
`pdftotext -layout` for PDFs with pypdf fallback):

- Graph inbox scan with watermark state
  (`~/.local/state/ylg-email-sync/state.json`), 48h overlap,
  45d bootstrap, per-message retry, off-switch
  `~/.config/ylg-email-sync.off`, `--dry-run`.
- Parsers for all three signal classes:
  - Daily Statement PDFs (`daily_YYYYMMDD_00231489.pdf`) — per-order txn
    rows (txn id == order id, e.g. `S-20261211-18956`) + closing
    YLGBGUSD(BG) balance → authoritative `position_bg`.
  - Monthly Statement PDFs — B/F + BUY/SELL aggregates → position
    fallback + provenance.
  - Inline Thai order confirmations (no attachment) —
    `หมายเลขคำสั่งซื้อขาย` order no, qty BG, spot USD/BG, USD total.
- Merge contract (merge-not-overwrite, verified zero-diff against the
  live reconciled file): `position_bg` from newest daily-stmt close;
  `buy_lots` append with dual dedup (order-id substring OR
  date+bg+usd_bg tuple); LIFO sell→lot status flips on sync-owned
  (`src=ylg-email-sync`) entries only; `recent_bg`/`recent_cost_usd_bg`
  recomputed from newest held lot; `asks`/`usd_lots`/`note`/manual
  entries never touched (`usd_lots` opt-in via `ylg_sync` flag —
  Dec-2026 sells settle THB-direct via Paotang).
- Event ledger `~/gold-eval/ylg_email_events.jsonl`; trades.jsonl
  deliberately not written (monthly-aggregate rows would double-count).

## Job wiring

- `docs/ssot/infrastructure/ssot.jobs.yml`: new `ylg-email-sync` job,
  host `tony_dell`, `every: 30m`, `timeout: 10m`, `emit_run: true`.
- Rendered `systemd/generated/tony_dell/ylg-email-sync.{service,timer}`
  via `scripts/render-jobs.py` (`--check` OK, 462 jobs/8 hosts).
  Activates through the normal jobs-units-converge flow post-merge —
  NOT installed from dispatch.
- Re-render also corrected pre-existing gold-tg-report manifest/render
  drift (name + `every: 30m` → OnUnitActiveSec).
- `docs/ssot/jobs/experiments/2026-12-12-ylg-email-gold-position-sync.yml`
  — full runbook: signals, merge contract, caveats, verification.

## Verification (live, sandboxed)

Ran against real Graph mail on tony-dell creds with
`YLG_GOLD_EVAL=/tmp/ylg-test` (real `gold_position.json` copied; live
file untouched):

- 45d bootstrap: 273 inbox msgs → 13 YLG (4 buy + 3 sell confirms,
  5 daily + 1 monthly statements), errors=0. Confirm-mail order ids
  and prices match statement/slip records exactly; failed/expired
  orders correctly produced no events.
- Merge into the reconciled file: **zero changes** (position_bg
  already 51, all buys deduped, recent_* stable).
- Synthetic lifecycle: new buy appended `held`, sell flipped it
  `sold-<date>` LIFO, manual lot untouched.
- Steady-state rerun: watermark scan only (~131 msgs/2 ylg),
  changes=0 — idempotent.
- `pdftotext` confirmed present on tony-dell (`/usr/bin/pdftotext`).

Known-by-design warning: `unmatched_sell_bg=15.0` — Dec sells exceed
sync-owned lots because pre-sync/manual lots aren't auto-attributed;
manual entries untouched, position still reconciled from stmt close.

Commit: `a2c39e79aeb` on `dispatch/20261212-171951-source-tonezzz-hotmail-com-via`
(7 files, +963/-3). No push per dispatch rails.

lessons:
- Graph `@odata.nextLink` pages are absolute URLs — helpers that prepend the base URL 400; follow nextLink verbatim.
- `attachments` `$select` cannot include `contentBytes` (400) — it's returned by default; omit it from select.
- YLG "daily" statements are NOT daily — only some trade days get one (Dec-9/10/12-2026 gaps); confirm mails are the per-trade record, statements the balance authority.
- Confirm-mail order id == daily-statement txn id (B-/S-YYYYMMDD-NNNN) — free dedup key across both signals.
- Manual `buy_lots` entries lack `order_id` — dedup needs a (date,bg,usd_bg) tuple fallback or backfilled buys double-append.
