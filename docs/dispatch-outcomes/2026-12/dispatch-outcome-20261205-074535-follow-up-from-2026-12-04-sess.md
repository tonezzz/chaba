# Dispatch outcome — 2026-12-05 follow-up: Takeout gold slips

Card: `process-google-photos-takeout-export-ext-7bb71b` (OPS-1732)

## What was found

The 2026-12-04 session's fleet pipeline had already finished: Takeout zips
extracted to `gdrive:takeout-nest/extracted/photos/` and an overnight
classification pass produced per-album verdict JSONL under
`gdrive:takeout-nest/classified/index/` (1,484 images, 331 slip hits).

This session picked up at the gold-trading step:

- Filtered verdicts → 39 `gold_shop` rows → 33 unique YLG slip images
  (deduped by content-hash filename across albums).
- Ran a second VLM pass (OpenRouter `google/gemini-2.5-flash-lite`, key from
  `~/.config/secrets/openrouter.env` on mn01) extracting side, weight in
  บาททอง (BG), USD/BG price, executed-vs-pending status, and order IDs.
- Verified the one previously-failed classification (`IMG_3401`) via the same
  VLM — it is a KBANK transfer, not gold. Classification coverage is complete.

## What changed (all on gdrive:Gold Trading Slips/)

- `Buy Slips (สลิปซื้อทอง)/` — 21 images (was empty)
- `Sell Slips (สลิปขายทอง)/` — 12 images (was empty)
- PnL xlsx — new sheet `Takeout Slips 2025-2026` (33-row register + summary);
  original `Gold Trading Summary` sheet and formulas untouched.
- Report docx — appended appendix section + 34-row table.
- Machine register: `gdrive:takeout-nest/classified/gold-slip-register.json`
- Trail: `docs/ssot/jobs/reports/2026-12-05-takeout-gold-slips.yml`

## Results / counts

- 17 executed buy fills: 14 in Oct 2025 (≈20.6 BG, ≈$41.7k @1846–1998 USD/BG)
  + 3 in Nov–Dec 2026 (15 BG, ≈$26.7k @1731–1838 USD/BG)
- 13 pending orders: 8×10 BG sell limits (Dec 2025, @2028–2065) + 5 small
  Aug-2026 orders — pending = screenshot-time state; the 8 Dec sells are
  almost certainly amended orders on one position, not 80 BG of trades.
- 3 failed buy attempts (Oct 2025).
- Only the @2028.29 sell matches the existing PnL ledger. The ledger's other
  Dec-2025 rows have no slip match (likely sourced from the manual
  `2026 Tony Investment.xlsx`). FX settlement columns can't be derived from
  slips, so new transactions live in the register sheet pending Tony's
  confirmation — flagged on the card.

## How to verify

- `rclone lsf "gdrive:Gold Trading Slips/Buy Slips (สลิปซื้อทอง)"` → 21 files
- `rclone lsf "gdrive:Gold Trading Slips/Sell Slips (สลิปขายทอง)"` → 12 files
- Open the PnL xlsx → sheet `Takeout Slips 2025-2026`
- `rclone cat gdrive:takeout-nest/classified/gold-slip-register.json`

## Lessons

- rclone copyto over Drive files fails with "can't update google document
  type" — retry with `--drive-import-formats <ext>`; mime stays Office-native.
- YLG slips quote weight in บาททอง (BG); VLMs call it "grams" — sanity-check
  weight×price=total before trusting units.
- Slip "pending" status is screenshot-time state; pending limits are often
  amendments of one position — don't sum pending weights as trades.
- Gold purchases paid by bank transfer can't be detected from classifier
  metadata (recipient names vary) — possible residual gap worth noting.
