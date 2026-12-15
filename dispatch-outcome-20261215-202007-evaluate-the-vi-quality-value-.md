# Dispatch outcome — god-vi-quality-value (attempt 2)

## Result

**VI Quality-Value God evaluated under the full contract → verdict
recommendation: INCUBATE (registry status `incubate-paper`).**

The live `vi-paper.py` selector (vi-score v1abs: score≥60 &
price≤0.77·IV gated book, top-quintile fallback, EW, quarterly,
0.4% RT) simulated on the **true PIT TH universe**
(`docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.json`,
`sims["pit:v1abs"]`, window 2022-06-30 → 2026-12-14, 18 rebalances):

| metric | book | bench (EW PIT candidates) |
|---|---|---|
| total return | **−0.2%** | −10.6% |
| CAGR | −0.04% | −2.48% |
| Sharpe | 0.09 | n/a |
| maxDD | −47.2% | n/a |
| excess | **+10.4pp** | — |
| quarterly hit | 72.2% (3/5 years) | — |

Sensitivities: `pit:rank` +36.4% total / Sharpe 0.48 (scorer-semantics
divergence is the biggest open question); `current80:v1abs` +61.8% /
Sharpe 0.70 — survivorship bound ~21.8pp on excess. Turnover 33.5%
one-side/rebalance, cost drag 0.45pp/yr.

## What was delivered (commit 5ab00d035fb on dispatch branch)

- `docs/reports/trading-strategy-eval/vi-quality-value/scorecard.json`
  + `scorecard.md` — schema-conformant (`trading-strategy-scorecard/v1`,
  definition_hash `e498146a82bdc71c`), with hit rate, turnover, cost
  drag, per-year regime splits, 3 sensitivity legs, verification block.
- `experiments/trading-strategy-eval/strategy-registry.json` —
  `vi-quality-value` moved `deferred_or_reference` → `strategies`
  (status `incubate-paper`) with frozen `exact_rules`, `registered:
  2026-12-13`, `holdout_start: 2026-12-13` / `holdout_end: null` (open —
  the live vi-paper-ledger IS the frozen forward OOS), decision block,
  survivor-verdicts line. Surgical text edit (no reformat churn).
- Survivorship/PIT audit (card item c) — **already completed same-day
  by sibling edge-exhaust cards**; folded in, not redone:
  `pit-universe-delisted-2026-12-15` (12 unscorable delisted names =
  3.6% of candidate-quarters; residual bound ~1–3pp on excess; honest
  PIT bench 2.0pp *worse* than reported) and `vi-score-pit-audit`
  (TH Yahoo fundamentals keyed on period-end; 150d lag is the PIT
  guard). VI panel is NOT survivorship-free but the bias is bounded.
- `experiments/trading-strategy-eval/god_wiki_pages.py` — now loads
  per-God scorecards from `docs/reports/trading-strategy-eval/*/
  scorecard.json`; Vi-Quality-Value page regenerated with real
  scorecard table + published to `Reports:Trading-Gods/Vi-Quality-Value`
  (pageid 557, revid 1817, verified via revisions API — content read
  needs wiki login, write door returned MediaWiki Success).
- `docs/ssot/jobs/trading/2026-12-15-god-vi-quality-value.yml` — trail.
- Follow-up card `vi-scorer-semantics-respec` filed (rank vs v1abs
  divergence; register as shadow variant before touching live selector).
- Card comms updated; vi-paper-ledger untouched (research-only).

## Why incubate, not adopt/reject

PIT absolute return ≈ flat and maxDD −47% argue against adopt; but the
book beats its honest EW-candidate bench by +10.4pp with 72% quarterly
hit, no kill signal, kill/promotion machinery already live, and the
rank-scorer leg shows the signal carries real information. Forward OOS
(ledger live since 2026-12-13) is the arbiter — re-score at ≥4
quarterly refreshes. Verification state `insample-only` (holdout ~2
trading days old).

## How to verify

- Scorecard: `docs/reports/trading-strategy-eval/vi-quality-value/
  scorecard.md`; JSON validates against scorecard-schema required
  fields.
- Registry: `strategies[id=vi-quality-value].status ==
  "incubate-paper"`, `holdout_start == "2026-12-13"`.
- Wiki: `Reports:Trading-Gods/Vi-Quality-Value` revid 1817.
- Numbers trace to `sims["pit:v1abs"]` in
  `docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.json`.

lessons:
- god_wiki_pages.py --emit regenerates ALL .wiki files — Pit-Liquidity-Premium.wiki had a newer hand-edit in HEAD the generator didn't know; always `git diff` every regenerated page and revert regressions before committing.
- strategy-registry.json is hand-formatted (mixed unicode escapes, trailing-zero floats) — never json.dump the whole file; do surgical text edits and re-validate with json.loads.
- VI survivorship/PIT audit was already done by same-day sibling cards (edge-exhaust-vi-th-pit-book, pit-universe-delisted, vi-score-pit-audit) — check docs/reports/edge-exhaust/ before re-running expensive PIT sims.
- board-api /wiki/page is write-only and the wiki login-walls anonymous reads; verify publishes via api.php revisions metadata (revid/size), not content fetch.
