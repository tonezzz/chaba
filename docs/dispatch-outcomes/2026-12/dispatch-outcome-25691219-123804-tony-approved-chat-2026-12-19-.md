# Dispatch outcome — lab-gold-book-recovery-study (attempt 2)

## What was done

Analysis+advisory study of Tony's 51 BG YLG gold book, per card spec.
Read-only over `~/gold-eval/*` and lab CSVs; deliverable committed on
dispatch branch `dispatch/25691219-123804-tony-approved-chat-2026-12-19-`
(commit `96083b7`, not pushed).

**Deliverables**
- `docs/reports/gold-book-recovery-2026-12-19.md` — full analysis:
  floor map, THB/USD basis split, lot-level, regime verdict, scenario
  grid, RBA context, draft My-Gold-Portfolio advisory (not posted).
- `docs/ssot/jobs/trading/2026-12-19-gold-book-recovery-study.yml` — trail.
- `.dispatch-scratch/gold_book_analysis.py` — reproducible scratch script.

## Key results

- **Data bug found + worked around:** `buy_lots` B-20251006-905 has
  `bg:1.1` (correct partial remainder — 0.9 BG was consumed by Dec-2025
  sells, reconciles exactly: late tranche 46.1 + 0.9 = 47 BG sold) but
  `usd_total:3693.70` still carries the full 2.0 BG order value.
  Corrected held cost $106,280.09 (avg $2,083.92/BG), not the filed
  $107,942.26/$2,116.51 — headline "−18%" is really **−16.6% USD /
  −11.4% THB**. Position file is sync-owned: flagged in report + card
  comms, not edited.
- **Floor:** ฿60,750/BG = xau*thb ≥ 128,462.7; current −2.2%. Retest
  needs XAU ~3,757 (+2.2%) — the gold leg does the work; USDTHB
  >34.955 hasn't printed since 2024-08. Floor is alert-only state,
  not an action trigger.
- **Basis:** purchase fx eff 32.18 vs current ~34.3 → baht weakness
  HELPED ~6%; THB-basis BE ≈ XAU 4,148, USD-basis ≈ 4,407. XAU 4,140
  (RBA avg-sale) ≈ THB-basis breakeven (−0.2% at 34.19).
- **Lots:** Mar-2026 cluster 19 BG (37% of book) @XAU~5,141 BE is the
  deep core (−28.5%); Sep-Oct-25 20 BG near BE (~3,824). Lot treatment
  changes accounting only (BG fungible).
- **Regime:** HOLD is mechanically correct — sell_window needs
  r5>+3%/5d + thb_state above + USDTHB ≤34.85 (r5 −0.2%); asks=[],
  usd_lots=[] → zone/usd_convert dormant; weak-baht >34.85 blocks the
  sell trigger even on spikes.

## How to verify

- Report tables recomputed by `.dispatch-scratch/gold_book_analysis.py`
  (run with `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python`).
- Live cross-check: `curl -s https://register.ylgbullion.co.th/api/price/gold
  -H 'Referer: https://www.ylg.co.th/'` → bar96.tin 59,300 (2026-12-19).
- watch.py trigger logic quoted verbatim in report §2/§5.

## Notes / follow-ups (not done — out of scope)

- `gold_position.json` buy_lots usd_total fix + optional
  `cost_basis_audit.py` check (`usd_total ≈ bg*usd_bg`) — flagged on
  card; file is sync-owned.
- My-Gold-Portfolio advisory section drafted (report §7) — needs Tony
  review before posting; my_gold.py auto-posts only on state change.

lessons:
- buy_lots partial remainders keep the FULL order's usd_total — always
  recompute held cost as bg*usd_bg and reconcile lot sums against
  ylg_ledger.jsonl (stmt-verified) before quoting avg cost.
- cost_basis_audit.py validates bg-sum vs position_bg and usd_bg-vs-
  parity only — it cannot catch stale usd_total on partial lots.
- The "floor" in this system is the GATA association buy-back price
  (฿60,750/BG 96.5%, announced 2026-12-05) tracked as alert state in
  watch.py — not a trade trigger; sells only arm via sell_window
  (r5>+3% + THB>med20 + USDTHB<=34.85).
- Attempt-1 failure was executor-side (claude lane on tony-omen died in
  5s), not task-side — rerun on tony-dell/devin lane completed cleanly.
