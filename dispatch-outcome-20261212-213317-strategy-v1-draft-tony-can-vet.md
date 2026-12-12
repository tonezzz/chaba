# Dispatch outcome — paper-trade-new-ideas-gold-strategy-oos-c5cc03

## What I found

The card's deliverable was already built and deployed by earlier
sessions (comms trail 2026-12-07 → 2026-12-12):

- `experiments/gold-thb-usd-causality/live/paper_trade.py` implements
  STRATEGY v1 faithfully — FLAT->BUY on `r5_xau<=0` + USD/THB below its
  20d median (0.03 hysteresis dead-band) + not weak-baht (>34.85);
  LONG->SELL gold leg on `r5_xau>+3%` + THB above median + neutral
  regime; USD_LEG converts within 21 calendar days or immediately when
  THB > median; regime override at 34.85/30.90. P&L in THB per
  baht-weight bar (0.4729 oz fine), daily ledger logs signals +
  position + mark-to-market.
- Job `gold-paper-trade` is declared in `docs/ssot/infrastructure/
  ssot.jobs.yml` and rendered for tony-dell
  (`docs/ssot/generated/jobs.tony_dell.yml`): daily 06:45/06:48 ICT,
  replays ledger idempotently, writes `~/gold-eval/paper/
  ledger_{oos,oos-vol}.csv` + `summary_*.json`.
- Companion live layer already exists: `watch.py` (*/30min TG
  transition alerts), `my_gold.py` (hourly Education page),
  `gold_tg_report.py`, dead-man watchdogs, MTF observe-only columns
  (OPS-2214), volume-filter variant `oos-vol`.
- Prior dispatch attempts failed at profile admission
  (ops-readonly/stage-lane mismatch), not on the work itself — nothing
  to re-do.

## What changed in this dispatch

- Added status/verification trail:
  `docs/ssot/jobs/experiments/2026-12-12-gold-oos-paper-trade-status.yml`
  — spec-vs-code mapping, live verification commands, current ledger
  status (baseline -4,787.72 THB after 1 roundtrip, LONG ~+228 THB MTM
  @2026-12-11; oos-vol flat), and the still-open Tony-veto params.

## Result

No code changes needed — verified the implementation matches the card
spec and the OOS window (2026-11-01 → 2026-10-31) is being scored
daily. Open items remain Tony's: veto/confirm the invented params
(20d median gate, 21d conversion deadline, 34.85/30.90 regime lines)
and the BG-unit + hysteresis refinements vs the literal spec.

## How to verify

- Repo: `experiments/gold-thb-usd-causality/live/paper_trade.py`;
  `docs/ssot/infrastructure/ssot.jobs.yml` (`gold-paper-trade`).
- Live (tony-dell): `systemctl --user list-timers | grep gold`,
  `tail ~/gold-eval/paper/ledger_oos.csv`,
  `cat ~/gold-eval/paper/summary_oos.json`.

lessons:
- Plain-scalar YAML list items break on `: ` inside the text — use `—` or quote; jobs/*.yml status files hit this twice.
- This card's "failure" was dispatcher profile admission (stage/lane/quota), not the work — check comms before assuming code is missing.
- gold-paper-trade writes ledgers under ~/gold-eval/paper on tony-dell (runtime, not committed); repo has scripts + ssot.jobs.yml declaration only.
