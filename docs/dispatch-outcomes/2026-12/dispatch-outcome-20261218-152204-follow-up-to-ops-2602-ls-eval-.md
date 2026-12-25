# Dispatch outcome — sector-ls-v2 (OPS-2621 follow-up)

Card: `sector-ls-v2-cover-on-demotion-rule-real-0fca7f`

## What was done

Built the v2 execution-realistic LS eval and forward paper ledger for
the gated dollar-neutral fine-sector mom12 strategy, on top of the
same-day feasibility work (OPS-2618 memo + set-short-leg-feasibility).

- `experiments/gold-thb-usd-causality/research/set_sector_ls_v2.py` —
  stock-level LS sim: cover-on-SET100-demotion (first non-member
  trading day after membership gap), real SBL borrow 3.5%/yr
  calendar-accrued on outstanding notional + 10bp/roll spread, no
  short entry across XD/XR/XW/XB/SPLIT ex-dates, uptick flagging,
  regime6m gate. Six variants reported.
- `experiments/gold-thb-usd-causality/live/set_sector_ls_paper.py` —
  mark-only monthly ledger sibling of set_sector_paper.py, same engine.
- `docs/reports/set-sector-ls-v2-2026-12-18.{md,json}` + `ls-v2-*.csv`
  variant ledgers; seed paper ledger in
  `docs/reports/set-sector-ls-v2-ledger/` (ledger + summary + 73-cover
  detail JSON).
- `strategy-registry.json` — sector-mom12-ls stays **candidate**;
  exact_rules/evidence/execution_notes updated with v2 results.
- `daily_loop.py` — plan text updated (ledger now wired).
- `ssot.jobs.yml` + regenerated `systemd/generated/tony_dell/
  set-sector-paper.service` — job now also runs the LS ledger (full +
  oos tags). **Install pending:** `render-jobs.py --host tony_dell
  --install` must run AFTER merge + chaba-repo-sync pulls
  `live/set_sector_ls_paper.py` into the tony-dell exec checkout —
  installing earlier would make the monthly run fail on a missing file.

## Result (2007-01 → 2026-12, n=239mo / 137 invested)

| variant | total% | CAGR% | Sharpe | maxDD% |
|---|---|---|---|---|
| v2_realborrow (primary) | +205.3 | 5.78 | 0.53 | −28.3 |
| stock_sym15 | +330.0 | 7.61 | 0.67 | −23.5 |
| v1replica (stock-level, flat asym) | +266.4 | 6.75 | 0.59 | −30.6 |
| v2_nodemote | +179.1 | 5.30 | 0.49 | −26.6 |
| v2_noca | +241.3 | 6.37 | 0.57 | −32.1 |
| v2_borrow2x (7%/yr) | +106.9 | 3.73 | 0.37 | −33.9 |

vs LO gated ledger +358.7%/Sharpe 0.55/maxDD −44.1%; SET +112.6%.

Key findings:
- **Cover-on-demotion: 73 real events** (~0.5/invested-month, clustered
  post-review); drag −7.9% total — covering HELPED (demoted names
  rebounded). Rule is mandatory and cheap.
- **Real borrow is slightly WORSE than v1's flat assumption**, not
  better: 3.5%/yr on standing notional ≈ 0.29%/mo invested vs v1's
  0.45% × turnover ≈ 0.15%/mo effective. Borrow fee is the dominant
  sensitivity (2× fee → Sharpe 0.37).
- **v1's Sharpe edge does NOT survive**: 0.53 vs LO 0.55 = parity;
  remaining LS advantage is ~16pp smaller maxDD + optionality. Kept
  registry candidate; forward ledger is the arbiter.
- **Uptick rule never bound**: worst held-name prior-day return
  −7.96% across 3,708 short name-months.
- CA-exclusion cost ~36pp total (141 skips) — a SET rule, not optional.

## How to verify

```
cd experiments/gold-thb-usd-causality
python3 research/set_sector_ls_v2.py --from 2007-01-01 --out /tmp/lsv2
python3 live/set_sector_ls_paper.py --from 2007-01-01 --tag sector-mom12-ls --regime6m --out /tmp/lsv2-ledger
```
(needs gitignored data/: set.csv, set_constituents_pit.csv,
set_pit_sectors.csv, set_pit_stocks/ — rsynced from tony-dell exec
checkout; plus ../trading-strategy-eval/corporate-actions-v1.jsonl)

## Notes / follow-ups

- Job install on tony-dell pending merge (see above).
- SBL borrow inventory (~70% notional coverage) and on-call recall
  remain operational risks outside the model.
- Lab data was rsynced into the worktree's gitignored
  `experiments/gold-thb-usd-causality/data/` — not committed.

lessons:
- PIT membership CSVs are per-review-period rows: contiguous
  valid_to→valid_from boundaries are NOT demotions — always scan for a
  real membership gap before treating an interval end as an exit event.
- Flat %-of-turnover cost models flatter low-turnover books vs
  standing-notional carry (borrow fees accrue on holdings, not trades).
- strategy-registry.json mixes literal UTF-8 and \uXXXX escapes —
  surgical text edits only; json.dump round-trips create huge diff noise.
- Dispatch worktrees lack the gitignored lab CSVs — rsync
  data/set*.csv + set_pit_stocks/ + set_index_reviews/ from
  tony-dell exec checkout; the chaba venv lives at
  ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv.
