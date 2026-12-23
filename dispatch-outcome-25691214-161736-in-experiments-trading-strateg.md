# Dispatch outcome — strategy-eval-holdout-registry-hygiene

Card: `strategy-eval-holdout-registry-hygiene` (ref BEN-2418). Commit `ebde817b306` on `dispatch/25691214-161736-in-experiments-trading-strateg` (not pushed).

## What changed

**(a) Dead variants registered for provenance** — the card premise was slightly stale: `mom6`/`dualmom`/`trend` stock-level variants were never entries in `strategy-registry.json` (only the 3 wave-1 Gods were registered in slice 1). They are now explicit registry entries with `status: dead`, `status_reason: p-it-artifact`, `wave: null`, and an evidence pointer to `docs/reports/2026-12-13-set-momentum-pit-universe.md`:
- `stock-mom6` ← `live/set_factor_paper.py --score mom6`
- `stock-dualmom` ← `live/set_stock_paper.py --strategy dualmom`
- `stock-trend` ← `live/set_stock_paper.py --strategy trend`

`score_wave1.py` skips `status=dead` and names them in scorecard `data.notes` — listed for provenance, excluded from wave scoring.

**(b) Holdout discipline** — `scorecard-schema.json` + `score_wave1.py` now emit per-strategy `registered` (rule-freeze date), `holdout_start`/`holdout_end`, and a required `verification` block. Implemented literally per spec: `verified` iff evaluation window ends before the registry registration date OR a declared frozen holdout exists; otherwise `insample-only`. `validate_scorecard` enforces the new fields; schema validates clean (checked with `jsonschema`).

**(c) Re-scored wave1** — `docs/reports/trading-strategy-eval/` regenerated against tony-dell exec-checkout data (end 2026-12-11) + `~/set-eval/paper` summaries. `sector-mom12` was promoted out of `deferred_or_reference` into `strategies` as `incubate-paper` and is scored via a new `paper_summary` path (surfaces the `set-sector-paper` ledger summary JSON — no evaluator re-implementation). Result: 3 wave-1 strategies `verified` (windows end 2026-12-11, before their 2026-12-14 registration), `sector-mom12` `insample-only` (no registered date, no holdout — its window was produced by an in-sample eval that selected the variant on the same window).

## Interpretation flag for Tony

"Verified" per the literal spec means *closed pre-registration window*, not *verified OOS edge* — wave-1 scorecards verify because their windows closed before the 2026-12-14 registration. Once data extends past a registration date, a scorecard flips to `insample-only` unless a `holdout` block is declared in the registry — that is the intended forcing function. If the stricter reading was intended (verified requires post-registration OOS data), flip one comparison in `verification_for()` (`score_wave1.py`). Documented in `docs/ssot/jobs/experiments/2026-12-14-strategy-eval-holdout-registry-hygiene.yml` and the README.

## How to verify

- `python3 -c "import json; d=json.load(open('docs/reports/trading-strategy-eval/wave1-scorecards.json')); [print(s['id'], s['verification']['state']) for s in d['strategies']]"` → neglect/liquidity-gated/mai `verified`, sector-mom12 `insample-only`.
- `git show ebde817b306 -- experiments/trading-strategy-eval/strategy-registry.json` → dead variants + sector-mom12 entries.
- Regenerate: `python3 experiments/trading-strategy-eval/score_wave1.py --data <gold-lab data dir> --out docs/reports/trading-strategy-eval --paper-dir ~/set-eval/paper`.

## Notes

- Basket metrics unchanged (window still ends 2026-12-11); liquidity-gated-momentum total drifted 15.98%→15.68% from refreshed stock CSVs — position CSVs regenerated accordingly.
- `oracle_replay.py` unaffected (reads ledgers, not scorecards).
- Trail doc: `docs/ssot/jobs/experiments/2026-12-14-strategy-eval-holdout-registry-hygiene.yml`.

lessons:
- The card's premise can be stale vs the registry — verify actual file state before assuming entries exist; registering the dead variants for provenance satisfied the intent.
- score_wave1.py has no jsonschema dep by design; validate_scorecard is the enforced check — keep it in sync with scorecard-schema.json manually.
- Paper-ledger summaries in ~/set-eval/paper are the cheapest honest evidence source for pilot strategies — a `paper_summary` registry field avoids re-implementing evaluators.
