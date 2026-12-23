# dispatch outcome — god-pit-native-liquidity-premium (2026-12-15 19:09, tony-omen)

## What this run was

Spawned by Tony's 19:07 answer to open request `merge-conflict-5`
("resolve — let devin resolve the conflict and land it") on card
`god-pit-native-liquidity-premium`. The card's research work was already
complete and merged; this run verifies the conflict resolution actually
landed and leaves the trail.

## Findings (all verified against origin/master @ 759d5939e90)

- **All five stale dispatch branches are ancestors of origin/master** —
  `git merge-base --is-ancestor` passes for
  `origin/dispatch/20261215-{110249,110619,111717,135141}-new-god-candidate-per-tony-dir`
  and `origin/dispatch/25691215-164242-new-god-candidate-per-tony-dir`.
  The 16:46 tony-dell run absorbed 110249/110619 via `-s ours` merges into
  its own branch, which auto-merged to master — so merge-conflict-5's
  referenced branch can no longer conflict. merge-sweep's ancestor
  re-check will close the request on its next pass (conflict_sig gate
  prevents re-minting).
- **Registry**: `experiments/trading-strategy-eval/strategy-registry.json`
  carries `god-pit-liquidity-premium`, `status: "reject"`, registered
  2026-12-15, with full evaluation block (raw +756% was corporate-action
  artifact; scrubbed decile +75.8% vs +2.4% EW bench, Sharpe 0.40) and a
  `decision.outcome: "recommend-reject"` note — edge exists only in
  sub-1M-THB/day names, negative at >=5M floors and in the 2025-end
  subperiod.
- **Scorecard + Oracle artifacts**:
  `docs/reports/god-pit-liquidity-premium-2026-12-15/` (raw) and
  `docs/reports/god-pit-liquidity-premium-2026-12-15-scrub/` (scrubbed:
  ledger_*.csv, pit-scorecard.json / scrub-scorecard.json,
  pit-oracle-replay.json, bench_ew/median_universe.csv).
- **Report**: `docs/reports/2026-12-15-god-pit-liquidity-premium.md`.
- **Wiki benchmark table**: machine-owned — `god-benchmark-wiki-refresh`
  job (docs/ssot/jobs/trading/2026-12-15-god-benchmark-wiki-refresh.yml)
  splices registry state into Reports:Trading-Strategy-Evaluation-Program
  daily; the 16:44 run also hand-refreshed the Pit-Liquidity-Premium page
  with the reject verdict.
- **Verdict**: Tony already answered the verdict request
  (`pit-native-liquidity-premium-all-listed-47b7f0`) = **reject** at
  11:17. Card sits in review/doing awaiting merge-sweep bookkeeping only.

## Result

No code changes required — the deliverable spec was fully satisfied by
prior runs and merged to master. This session contributes the outcome doc
and card comms confirming merge-conflict-5 is stale.

## How to verify

```
for b in 20261215-110249 20261215-110619 20261215-111717 20261215-135141 25691215-164242; do
  git merge-base --is-ancestor origin/dispatch/$b-new-god-candidate-per-tony-dir origin/master \
    && echo "$b: ancestor of master"
done
python3 -c "import json; r=json.load(open('experiments/trading-strategy-eval/strategy-registry.json')); print([s['id']+':'+s['status'] for s in r['strategies'] if 'pit-liquidity' in s['id']])"
ls docs/reports/god-pit-liquidity-premium-2026-12-15-scrub/
```

lessons:
- merge-conflict requests can outlive their cause: a later `-s ours` absorption on a sibling dispatch branch makes the flagged branch an ancestor of master — verify `merge-base --is-ancestor` before attempting any manual conflict resolution.
- For "resolve the merge conflict" dispatches, the cheapest correct resolution may already exist upstream; check branch ancestry first, then just document.
