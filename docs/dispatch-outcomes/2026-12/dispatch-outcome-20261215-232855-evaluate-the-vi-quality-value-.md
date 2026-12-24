# Dispatch outcome — god-vi-quality-value (attempt 3, verify-only)

## Result: NO-OP — all deliverables already landed upstream

Attempt 2 (dispatch `20261215-202007`, merged as `6ab327263dd` →
origin/master at 20:33) completed the full card contract. Tony's
20:45/20:50 "retry requested" re-armed an already-satisfied card; this
run verified each done-when item against HEAD and found nothing to
change. vi-paper ledger untouched (research-only respected).

## Verified state (all in HEAD)

- **(a) exact_rules frozen** — `experiments/trading-strategy-eval/
  strategy-registry.json` → `strategies[id=vi-quality-value]`,
  `status: incubate-paper`, `registered: 2026-12-13`, full
  `exact_rules` block (universe/scoring/selection/rebalance/cost/
  benchmark/kill_criteria/shadow_variants/layer2_excluded), decision
  block `verdict: incubate`.
- **(b) unified scorecard** —
  `docs/reports/trading-strategy-eval/vi-quality-value/scorecard.{json,md}`,
  schema `trading-strategy-scorecard/v1`, definition_hash
  `e498146a82bdc71c`: PIT canonical leg −0.2% total vs −10.6% honest
  EW-PIT bench (+10.4pp), CAGR −0.04%, Sharpe 0.09, maxDD −47.2%,
  q-hit 72.2%, turnover 33.5% one-side/rebalance, per-year regime
  splits, 3 sensitivity legs, verification block present.
- **(c) survivorship/PIT audit** — folded from same-day sibling cards
  (`docs/reports/edge-exhaust/pit-universe-delisted-2026-12-15`,
  `vi-th-pit-book`, `vi-score-pit-audit`): 12 dark delisted names =
  3.6% of candidate-quarters, residual bound ~1–3pp on excess.
- **(d) holdout registered** — `holdout_start: 2026-12-13`,
  `holdout_end: null` (open); live `vi-paper-ledger.json` is the frozen
  forward OOS. Scorecard verification state `insample-only` — correct.
- **(e) wiki per-God page** — `Reports:Trading-Gods/Vi-Quality-Value`
  (pageid 557) live; verified via api.php revisions metadata: current
  revid 1818, size 6899 bytes (non-empty; content is login-walled to
  anonymous reads). Repo source:
  `experiments/trading-strategy-eval/wiki-pages/Vi-Quality-Value.wiki`.
- Trail doc `docs/ssot/jobs/trading/2026-12-15-god-vi-quality-value.yml`
  committed; follow-up card `vi-scorer-semantics-respec` filed by
  attempt 2.

## Verdict recommendation (restated)

**INCUBATE** — flat absolute PIT return but +10.4pp vs honest bench,
72% quarterly hit, live kill/promotion machinery; rank-vs-v1abs scorer
divergence (+47pp on same universe) is the open question the shadow
books race. Re-score at ≥4 quarterly ledger refreshes.

## How to verify

- `git show 6ab327263dd --stat` — the merged deliverable set.
- `python3 -m json.tool` on scorecard.json; check
  `strategies[id=vi-quality-value]` in strategy-registry.json.
- Wiki: `api.php?action=query&prop=revisions&titles=Reports:Trading-Gods/Vi-Quality-Value`.

lessons:
- Retry-requested cards can be already-satisfied: attempt 2 merged at 20:33, Tony's retry at 20:45 re-armed it — always check `git log`/card comms for a prior DONE + merge before re-implementing.
- Wiki anonymous reads are login-walled; verify publishes via api.php revisions metadata (revid/size), never content fetch.
