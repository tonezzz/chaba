# Dispatch outcome — wave-2-expansion-tournament-fo

Card: `trading-wave2-replacement-god-tournament` (OPS-2445)
Branch: `dispatch/25691219-020831-wave-2-expansion-tournament-fo`
Commit: `60728762485` — "trading: wave-2 replacement-God tournament —
contract verdicts + registry entries" (6 files, +1381/−5; pre-commit
SSOT validation + ssot-optimize gate passed clean)

## What was done

Wave-2 replacement-God tournament for the trading-strategy-evaluation
program. Preconditions verified first: both gating lanes
(`trading-session-intraday-god-baseline`,
`trading-data-quality-execution-realism`) are `column: done` since
2026-12-14 — no Tony reorder needed.

Corrected stale card context: spec says "third active God joins
Neglect/Liquidity and MAI Dual-Momentum" — Neglect/Liquidity was
retired by Tony 2026-12-14; `wave_1` lists only `mai-dual-momentum`.
Tournament evaluates candidates for ANY God slot.

Method: **verdict layer over already-registered evidence — zero new
scored variants** (trials.cumulative_scored_variants stays 1,119). All
four candidates were checked against the same seven contract items
(frozen rules pre-scoring, cost model, PIT discipline, Oracle replay,
OOS separation, multiple-testing honesty, forward paper plan); every
candidate satisfies 7/7 with documented N/A reasons.

Verdicts:
- `vi-quality-value` → **paper** — PIT book −0.2%/Sharpe 0.09 but
  +10.4pp vs honest EW bench, 18 quarterly obs; forward book since
  2026-12-13, next read 2027-02-15.
- `sector-mom12` → **paper** — strongest equity candidate: verified
  holdout 2026-12-14→2027-03-31 (prior holdout-hygiene criticism
  resolved), BoP-PIT +362.7%/0.56, stock-basket +339.4%/0.59,
  basket-Oracle 1,093 episodes.
- `global-overnight-overlay` → **reject as God** — in-sample overlay
  +206.9%/0.53 vs base +358.3%/0.55 (~151pp foregone return for ~8pp
  DD; vetoed months +0.93%/mo FOR the book); daily lead-lag edge real
  but doesn't transfer to monthly gate. Overlay variant continues
  mark-only under `set-timing-overlay-paper`.
- `mean-reversion` → **reject** — family falsified 2026-12-15 (5
  variants net AND gross negative); card's freeze-a-simple-hypothesis
  conditional not met (only hint is a sub-bucket of the dead family).

Recommendation presented to Tony via board request: **explicit
no-replacement** — neither survivor has a single OOS observation and
in-sample stats cannot promote at trials N=1119 (program-ledger). Re-
tournament triggers: sector holdout end 2027-03-31, vi 2nd refresh
2027-02-15, global-overlay-oos first rows ~2027-02.

## Deliverables (all committed)

- `docs/reports/trading-strategy-eval/wave2-replacement-tournament.md`
  + `.json` (schema `wave2-tournament/v1`)
- `experiments/trading-strategy-eval/wave2_tournament.py` — stdlib
  generator; reads committed registry + scorecards +
  `trading-verdicts-src` mirror (no gitignored data needed)
- `experiments/trading-strategy-eval/strategy-registry.json` —
  `wave: 2` on the four candidates, new `global-overnight-overlay`
  entry (wave:2, status:reject as God), `wave2_tournament` decision
  block per candidate, `updated: 2026-12-19`
- `experiments/trading-strategy-eval/README.md` — file entry
- `docs/ssot/jobs/trading/2026-12-19-wave2-replacement-god-tournament.yml`
  — job evidence
- Wiki: `god-benchmark-wiki-refresh` (idc03 daily) regenerates the
  `Reports:Trading-Strategy-Evaluation-Program` master table from the
  registry — new overlay row + wave-2 marks propagate on next run.

## How to verify

```bash
python3 experiments/trading-strategy-eval/wave2_tournament.py   # rewrites JSON deterministically
python3 -c "import json; json.load(open('experiments/trading-strategy-eval/strategy-registry.json'))"
```

Card comms carry the full outcome; a board request
(`wave-2-tournament-verdicts-are-in-docs-r-ea7042`) holds the
recommendation with clickable options — answer pending at dispatch end.

## Notes / caveats

- No card YAML edited (board-api only per rails); no push, no deploy,
  no new units — cited forward paper jobs already exist and run.
- `god_wiki_pages.py --emit` has a pre-existing regression:
  `Pit-Liquidity-Premium.wiki` regenerates as a stub (generator looks
  up `pit-liquidity-premium`, registry id is
  `god-pit-liquidity-premium`). Reverted the .wiki churn; live page is
  preserved by the refresh job's divergent-page skip. Worth a fix
  card if stub pages matter.

lessons:
- Dispatch worktrees for this program need NO data copy when the task is a verdict/synthesis layer — all scorecards, ledgers-via-trading-verdicts-src, and registry live in the repo; check `docs/reports/trading-verdicts-src/set-eval-paper/` before copying 1.4G of gitignored data.
- `strategy-registry.json` stores em-dashes as literal `\u2014` escapes — `edit` old_strings with a real `—` char silently fail to match; anchor on ASCII-only context.
- `god_wiki_pages.py --emit` can REGRESS committed .wiki stubs when registry ids drift from hardcoded builder lookups (pit-liquidity-premium case) — diff before committing emit output and revert unrelated churn.
- `wave_1` in the registry is only the score_wave1/shadow_alerts scoring set, not "all active Gods" — card specs written earlier may describe a stale roster; verify `wave_1` + per-strategy `status` before repeating claims like "third active God".
- The program's promotion gate is forward-OOS calendar time, not compute (program-ledger-2026-12-18): tournament/verdict cards should expect "no-replacement pending OOS" as the honest output and design re-tournament triggers around ledger read dates.
