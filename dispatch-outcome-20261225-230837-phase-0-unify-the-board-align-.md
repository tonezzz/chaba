# Dispatch outcome — phase-0-unify-the-board-align (attempt 2)

Card: `trading-meta-policy-chess-layer` (OPS-2712), program
`trading-strategy-evaluation-program`. Branch
`dispatch/20261225-230837-phase-0-unify-the-board-align-`, commit
`a2c92ddff0e` (18 files, +271,920). Not pushed, per dispatch rules.

## What was delivered

Phase 0 of the card: every named candidate book now has a common daily
mark-only NAV tape + signed position tape on one basis —
`set_pit_stocks` PIT universe, `set_pit_stocks_tr` total-return marks,
`cost_model_v2` per-name per-date costs — so phases 1–3 can combine them.

- **Builder**: `experiments/trading-strategy-eval/sleeve_tapes.py` —
  loads the TR panel + cost panel once, rebuilds each sleeve's frozen
  selection logic onto the common mark/cost basis (or re-emits committed
  ledgers where no TR series exists).
- **Tapes**: `docs/reports/trading-strategy-eval/sleeve-tapes/<sleeve>/{nav.csv,positions.csv}`
  for sector-mom12, sector-mom12-ls, vi-quality-value, mai-dual-mom,
  mai-dual-mom-sma200, gold-thb-bh.
- **Index/docs**: `sleeve-tapes/manifest.json` (per-sleeve source, price
  basis, cost basis, stats, conventions, honest `not_covered` list),
  `sleeve-tapes/README.md` (formats, verification, regenerate command),
  `sleeve-tapes/oracle-bound-smoke.{json,md}` (all six tapes parse through
  `stress_replay.py oracle-bound`).
- **Trail**: `docs/ssot/jobs/trading/2026-12-25-meta-policy-phase0-sleeve-tapes.yml`.

## Headline stats (common-basis re-marks)

| sleeve | window | total ret | CAGR | Sharpe(d) | maxDD |
|---|---|---|---|---|---|
| sector-mom12 | 2007-01→2026-12 | +638.3% | 10.53% | 0.772 | −33.7% |
| sector-mom12-ls | 2007-01→2026-12 | +237.5% | 6.28% | 0.644 | −27.3% |
| vi-quality-value | 2022-06→2026-12 | +2.6% | 0.57% | 0.128 | −45.7% |
| mai-dual-mom | 2015-06→2026-12 | +75.1% | 4.98% | 0.626 | −20.9% |
| mai-dual-mom-sma200 | 2015-06→2026-12 | +97.3% | 6.07% | 0.761 | −15.2% |
| gold-thb-bh | 1991-06→2026-12 | +1223.6% | 7.55% | 0.471 | −42.8% |

Cross-sleeve returns are marking-basis artifacts, not performance
verdicts — each keeps its own window/conventions where the canonical
basis has no TR equivalent (documented per-sleeve in the manifest).

## Verification

- sector-mom12: regime gate + invested flag agree **239/239** decision
  rows vs `ledger_sector_basket_daily.csv`; daily-return corr 0.989.
- sector-mom12-ls: monthly-return corr **0.987** vs the v2 LS ledger at
  all 239 earn-months.
- vi-quality-value: selections identical to committed pit:v1abs JSON;
  quarterly returns within ~0.1–1.4pp (marking-basis drift only).
- mai-dual-mom / -sma200: verbatim re-emit of committed ledgers.
- `stress_replay.py oracle-bound` parses all six tapes; the only contract
  violations are `regime_flips is null` on the four regime-less tapes —
  expected at Phase 0 (the regime column binds the Phase-3 combined
  meta-policy tape; Phase 1 produces the label).

## spec_coverage

- item: "PHASE 0 — unify the board: align every candidate book (sector-mom12, vi-quality-value, MAI dual-mom, gold, LS variants) to a common daily mark-only NAV on the same PIT universe + TR prices + cost_model_v2. Output: position tape per sleeve."
  status: done
  note: "6 sleeves taped under docs/reports/trading-strategy-eval/sleeve-tapes/ on set_pit_stocks_tr + cost_model_v2; sector-mom12-ls adds borrow/roll on top; manifest.json documents per-sleeve basis exceptions (MAI no-TR, gold B&H) and not_covered registry entries with reasons."
- item: "PHASE 1 — freeze the regime map: ONE regime label series (monthly risk-on/risk-off/chop/crisis) from existing features; frozen rules registered like a strategy"
  status: not-done
  note: "Out of this dispatch's phase-0 scope; regime_up columns on sector tapes are per-sleeve gates, not the unified map. Follow-on card needed."
- item: "PHASE 2 — pre-register ~5 switching rules (regime gate→flat, regime gate→gold, dual momentum, vol-targeting, drawdown circuit-breaker)"
  status: not-done
  note: "Phase-2 scope; depends on Phase-1 regime map + these tapes."
- item: "PHASE 3 — portfolio sim + oracle bound: combine sleeve tapes into one NAV with switching costs; hindsight-best regime assignment per month"
  status: partial
  note: "Inputs ready + contract smoke-verified (oracle-bound parses all tapes); the combined NAV sim and hindsight oracle are not built."
- item: "PHASE 4 — paper promotion: winner gets forward ledger, same TRL gates"
  status: not-done
  note: "Phase-4 scope; promotion gate is forward-OOS calendar time regardless."
- item: "EXPANSION: more sleeves (LS borrow-aware ledgers, CAND-1 breadth tilt, MAI proxy) added slowly; cadence layering; stress puzzles; survivor-correlation check"
  status: partial
  note: "Existing LS variant taped (sector-mom12-ls); remaining expansion sleeves documented in manifest not_covered with per-item blockers (canonical-cell selection, no committed book, wrong horizon, dead/reject)."

## How to verify

```bash
# regenerate (needs tier data symlinked + trade venv pandas)
python experiments/trading-strategy-eval/sleeve_tapes.py \
  --data experiments/gold-thb-usd-causality/data \
  --cost-panel data/cost-model-v2/cost_panel.pkl \
  --out docs/reports/trading-strategy-eval/sleeve-tapes
# spot-check vs canonical ledger
python - <<'EOF'
import pandas as pd
new = pd.read_csv('docs/reports/trading-strategy-eval/sleeve-tapes/sector-mom12/nav.csv', parse_dates=['date'])
old = pd.read_csv('docs/reports/trading-strategy-eval/sector-mom12/ledger_sector_basket_daily.csv', parse_dates=['date'])
m = new.merge(old, on='date', suffixes=('_tr','_raw'))
me = m[m['n_pick'].notna()]
print('regime agree:', (me['regime_up_tr']==me['regime_up_raw']).mean())
EOF
```

## Lessons

- `stress_replay.py oracle-bound` exits non-zero on regime_flips
  violations even for sleeve-input tapes — that check binds the Phase-3
  combined meta-policy tape, not Phase-0 sleeve inputs; treat sleeve
  smoke FAILs on regime_flips as expected, not regressions.
- The worktree `experiments/gold-thb-usd-causality/data` is a partial
  copy — `us_spx.csv`/`spx.csv` (stress_replay benchmarks) live only in
  `$DATA_DIR/gold-thb-usd-causality/data`; pass the tier path to
  `--data` for stress tooling.
- Committed-ledger passthroughs (MAI family) cannot be TR re-marked —
  MAI index has no total-return series; document the exception in the
  manifest rather than fabricating one.
- VI pit-book source artifact marks on its own TR frame (Yahoo
  adjclose + dividend proxy); the common-basis re-mark drifts ~3pp
  cumulative over 4.5y — expected, selections are what carry over.
- Per-invocation `--sleeves` runs overwrite manifest.json — always run
  the default all-sleeve build for the committed artifact.
