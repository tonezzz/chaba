# Dispatch outcome — god-pit-native-liquidity-premium (attempt 3)

## What was done

Evaluated the PIT-native liquidity-premium God candidate per spec: bottom-turnover
decile/quintile across **all listed names** in `set_pit_stocks` (290 tickers,
45-day liveness, no index-membership gate → PIT by construction), under the
standard score_wave1 contract (month-end rebalance, EW + drift, 0.15% turnover
cost, window 2016-01-04→2026-12-14).

Prior attempts failed on infra, not code: attempt 1 ran out of retry budget
after a provider rate-limit abort; attempt 2 recovered `score_god_pit_liq.py`
onto tony-dell but died to the same rate-limit wall. This run picked up the
intact scorer on tony-dell's exec checkout, hit one real bug (`~/CascadeProjects/
chaba/venv` lacks numpy → used `/usr/bin/python3`, numpy 2.3.5/pandas 2.3.3),
and completed all 7 variants + basket-Oracle.

## Results (headline)

| variant | total ret | Sharpe | vs EW bench (+83.5%) |
|---|---|---|---|
| decile (~23 names) | **+756.7%** | 1.12 | +673pp |
| quintile | +307.6% | 0.89 | +224pp |
| bottom10 | +259.1% | 0.60 | +176pp |
| decile+floor1M | +59.7% | 0.30 | −24pp |
| decile+floor5M | +640.8% | 0.34 | +557pp (2016-18 artifact) |
| decile+floor10M | **−45.0%** | −0.22 | fails |
| decile+floor50M | **−45.4%** | −0.18 | fails |

Median stock in universe: **−91.4%**. Pick median turnover ~0.3M THB/day.
Subperiods: loses to bench 2016-18, wins big 2019-21 and 2025+. Oracle: decile
110 episodes, constrained capture median 86.8%; alpha = few micro-cap
multi-baggers (JTS +716%, SAM, GJS).

**Verdict: REJECT** — real PIT edge but untradeable at size (fails the
executable-size/liquidity-floor gate); same economic mechanism as retired
neglect-liquidity, living exactly in the untradeable tail.

## Deliverables (commit 7a5afaa3acf on dispatch branch)

- `experiments/trading-strategy-eval/score_god_pit_liq.py` — scorer (was
  untracked on tony-dell only; now in repo)
- `experiments/trading-strategy-eval/strategy-registry.json` — new entry
  `god-pit-liquidity-premium`, status `dead`, full evidence block
- `docs/reports/2026-12-15-god-pit-liquidity-premium.md` — findings report
- `docs/reports/god-pit-liquidity-premium-2026-12-15/` — pit-scorecard.json,
  7 variant ledgers, EW+median bench curves, oracle replay JSON/CSV, basket
  position lots/paths/episodes
- **Wiki** `Reports:Trading-Strategy-Evaluation-Program` revid **1756**:
  restored from blank revid 1664 (OPS-2450 recurrence — page was empty again),
  added Gate 6 section + registry-table row + master-benchmark row. Readback
  verified non-empty (43,203 chars).

## Verify

- `python3 -c "import json;json.load(open('experiments/trading-strategy-eval/strategy-registry.json'))"`
- `ls docs/reports/god-pit-liquidity-premium-2026-12-15/` (15 artifacts)
- Wiki: pageid 519, revid 1756 — search "Gate 6" on the page.

## Notes for operator

- The wiki master page blanked AGAIN (revids 1650, 1658, 1664 all wrote len-0
  content; 1664 was the live revision when found). Restored + updated, but the
  writer that blanks it is still active — OPS-2450 (`wiki-page-write-readback-
  verification`) remains the fix; worth checking which job wrote rev 1664.
- tony-dell `~/CascadeProjects/chaba/venv` has no numpy; `/usr/bin/python3` is
  the working interpreter for these scorers.
- `score_god_pit_liq.py` still exists untracked on tony-dell exec checkout —
  identical copy now committed here; next sync will converge.

lessons:
- tony-dell chaba venv lacks numpy/pandas despite prior belief it had them — use /usr/bin/python3 (numpy 2.3.5, pandas 2.3.3) for trading-strategy-eval scorers.
- Wiki Reports:Trading-Strategy-Evaluation-Program was blanked a THIRD time (revid 1664, len 0) — same OPS-2450 failure mode; always readback-verify wiki writes and restore from last non-empty revid when found blank.
- board-api /wiki/page requires a `from` actor field ("from must be an actor or host/daemon name") — include `"from":"devin"` plus `id` in the POST body.
- set_pit_stocks panel = 290 tickers x 5116 days; full 7-variant + Oracle run completes in ~15 min on tony-dell via nohup — no need for venv.
- EW-bench vs median-bench divergence is the tell: median stock -91% over 2016-2026 means any "beat the median" claim needs the executable-size gate before believing it.
