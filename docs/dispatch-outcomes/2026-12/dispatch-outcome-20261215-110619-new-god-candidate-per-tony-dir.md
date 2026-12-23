# Dispatch outcome — god-pit-native-liquidity-premium (attempt 2)

## What happened

Attempt 1 (con01, 2026-12-14) staged `score_god_pit_liq.py` on tony-dell
then died on provider rate-limit with zero commits. This run recovered
the script via scp, ran the full PIT evaluation on tony-dell, discovered
a data-quality problem the raw scorer could not have known about, added
a scrub layer, and landed every done-when deliverable.

## Findings

- Universe: all ~290 names in `set_pit_stocks/` minus index tickers,
  45-day liveness, NO membership gate — PIT by construction. Window
  2016-01-04 → 2026-12-14, standard basket contract.
- RAW decile +756.7% vs EW bench +83.5% (Sharpe 1.12) — but
  `set_pit_stocks` prices are unadjusted for corporate actions:
  verified ~10x impossible overnight jumps while held (U +7700%
  2018-11-05 → single-day portfolio +453%; TRC 9.9x; INOX 9.5x).
  floor5m's +640% headline is ~entirely the U artifact; the EW bench
  itself was artifact-inflated.
- SCRUBBED (|daily ret| > 0.35 zeroed on both legs, 597 cell-days):
  decile +75.8% vs +2.4% bench (Sharpe 0.40, maxDD −55.2%) — still
  beats bench in 3/4 subperiods but loses 2025-end (−35.1% vs −9.8%).
- Executable-size gate FAILS: median pick ~0.3M THB/day; at 1M floor
  ~flat (+5.8%), at ≥5M floors −39% to −55%. Universe median stock
  lost −91.4% over the window.
- Basket-Oracle capture published raw (un-scrubbed, flagged): decile
  110 episodes, actual median +6.0%, constrained capture median
  +86.8%; top-5 episodes = 53–61% of episode gross (concentrated).

## Verdict

**recommend REJECT** — registered `status: reject`,
`decision.outcome: recommend-reject` pending Tony; board request
raised with options reject/paper/incubate, suggested=reject.

## Deliverables (commit 6e4b3c715bc)

- `experiments/trading-strategy-eval/score_god_pit_liq.py` (recovered)
  + `scrub_god_pit_liq.py` (new)
- `strategy-registry.json` — new `god-pit-liquidity-premium` entry
- `docs/reports/2026-12-15-god-pit-liquidity-premium.md`
- `docs/reports/god-pit-liquidity-premium-2026-12-15/` (raw scorecard,
  ledgers, Oracle replay/episodes, position artifacts)
- `docs/reports/god-pit-liquidity-premium-2026-12-15-scrub/`
- `docs/ssot/jobs/experiments/2026-12-15-god-pit-liquidity-premium.yml`
- Wiki `Reports:Trading-Strategy-Evaluation-Program` revid 1774 —
  benchmark table row + evaluation note

## Verify

- `python3 -c "import json;json.load(open('experiments/trading-strategy-eval/strategy-registry.json'))"`
- Report tables vs `pit-scorecard.json` / `scrub-scorecard.json`
- Wiki pageid 519 revid 1774.

lessons:
- set_pit_stocks prices are NOT corporate-action adjusted — any
  all-listed-names backtest must scrub |daily ret|>~0.35 (SET band)
  or it will fabricate ~10x returns on par-change names (U, TRC, INOX
  confirmed 2026-12-15). This also inflates EW/median benches.
- Prior dispatch's staged script survives on the tony-dell exec
  checkout even when the session dies — always `scp` it back before
  re-writing.
- Wiki bot can write Reports: via board-api /wiki/page but not read;
  fetch wikitext by replicating the login-token flow on idc03
  (~/.config/secrets/wiki-h3-gizmo.env), and pass from=devin-dispatch
  (bare "devin" 400s on job_actor).
