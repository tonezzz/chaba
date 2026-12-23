# Dispatch outcome — trading-trendline-phase2-t3-sensitivities (OPS-2723)

Attempt 3 (attempts 1–2 produced zero commits). Scored the phase-2-gated
T3 pivot-trendline strategy plus every declared-but-unrun sensitivity
cell for the trendline God family, under the unchanged eval contract.

## What changed

- `experiments/trading-strategy-eval/trendline_eval.py` — added frozen
  T3 engine `pivot_trendline_position` (5-bar fractal pivots confirmed
  at i+2; anchor = line through two most recent confirmed pivot lows,
  valid only slope>0; entry = close_t > trendline_value_t while flat;
  exit = close_t < most recent confirmed pivot low). Index legs only.
- `experiments/trading-strategy-eval/trendline_eval_phase2.py` (new) —
  phase-2 driver: T3 canonical x3 index expressions + T1 decile basket
  x6 + T1 pre-2016 index x18 + T2 decile basket x2 + T2 pre-2016 index
  x6 = 35 scored cells.
- `docs/reports/trading-strategy-eval/trendline-phase2/` — per-cell
  scorecards (`trendline-scorecards.{json,md}`) + 35 position ledgers.
- `docs/reports/trading-strategy-eval/trendline-god-family-phase2-2026-12-19.{md,json}`
  — family roll-up with verdicts and gate rationale.
- `experiments/trading-strategy-eval/strategy-registry.json` —
  `trials.cumulative_scored_variants` 1159 → 1194 (+35); T3 verdict
  recorded (candidate / INCUBATE-FORWARD weak); T1/T4 sensitivity
  outcomes appended; T2 stays reject; `pending_pre_registrations`
  marked fully consumed (trendline-god-family).
- `experiments/trading-strategy-eval/god_wiki_pages.py` — loader now
  reads `trendline-phase2/trendline-scorecards.json`; four family pages
  updated; `.wiki` files regenerated.
- Wiki published via board-api `/wiki/page` (readback-verified):
  `Reports:Trading-Gods/Trend-Donchian` revid 3075,
  `Trend-Donchian-Index` 3076, `Trend-Regression-Channel` 3077,
  `Trend-Pivot-Trendline` 3078.

## Results

- **T3** (ordinals 1160–1162): positive net on all 3 legs; idx-mai
  +101.8% / Sharpe 0.73 / NWt +3.25 / DSR 0.183 (untradable signal
  quality); idx-set50/100 NWt −0.47/−0.34, Sharpe 0.15–0.16, DSR ≤0.003.
  Verdict: INCUBATE-FORWARD (weak). Gate rationale recorded in the
  scorecard header: T1 phase-1 verdict incubate-forward (not falsified)
  + OPS-2708 overlay winners = gate met.
- **Decile cohort** (T1 basket x6 = 1163–1168; T2 basket x2 =
  1169–1170): statistically identical to quintile for T1 (best
  n120-low20 +24.5% / NWt −0.10 / DSR 0.009). T2 basket L60 decile
  +42.0% / NWt +0.17 / DSR 0.023 — only non-falsified T2 print, recorded
  not resurrected.
- **Pre-2016 index window** (`--index-history full`; T1 x18 interleaved
  1171–1192, T2 x6 = 1177–1178/1185–1186/1193–1194): confirms T1
  mechanism — all 6 idx-mai cells positive, 2 clear DSR ≥0.95
  (0.9522/0.9689, untradable); every set50/set100 cell keeps NWt<0.
  T2 remains falsified on all tradeable cells.

Contract held: PIT universe, 0.15%/side, split-half 2021-01-01, NW-t lag
5, per-cell DSR vs cumulative trials, scored window capped
2026-12-18 (holdout 2026-12-19 → 2027-06-30 untouched), every scored
parameterization incremented `cumulative_scored_variants`.

## How to verify

- `python3 -c "import json; d=json.load(open('experiments/trading-strategy-eval/strategy-registry.json')); print(d['trials'])"` → cumulative 1194.
- `docs/reports/trading-strategy-eval/trendline-phase2/trendline-scorecards.md` — all 35 cells.
- `docs/reports/trading-strategy-eval/trendline-god-family-phase2-2026-12-19.md` — roll-up.
- Wiki: `Reports:Trading-Gods/Trend-Pivot-Trendline` et al. (revids above).
- Commit `916553dd6ab` on `dispatch/20261219-204155-scope-all-pre-registered-in-st` (not pushed).

spec_coverage:
  - item: "T3 trend-pivot-trendline scored per phase-0 frozen definition (gate assessment recorded)"
    status: done
    note: "3 variants ordinals 1160-1162; gate-met rationale in scorecard header + roll-up"
  - item: "Decile cohort sensitivities (+6 T1 basket, +2 T2 basket)"
    status: done
    note: "ordinals 1163-1170; verdicts unchanged"
  - item: "Pre-2016 index window sensitivities (+18 T1, +6 T2)"
    status: done
    note: "ordinals 1171-1194 via --index-history full; T1 mechanism confirmed, T2 still falsified on tradeable cells"
  - item: "Registry status updates per verdict + trials reconciled + pending_pre_registrations reconciled"
    status: done
    note: "cumulative 1159->1194; pending_pre_registrations marked consumed; surgical edits, JSON validated"
  - item: "Deliverables trendline-god-family-phase2-2026-12-19.{md,json} scorecards + family roll-up"
    status: done
    note: "roll-up + trendline-phase2/ scorecards.json/md + 35 ledgers committed"
  - item: "Wiki per-God page updates for any survivor"
    status: done
    note: "4 family pages regenerated + published (revids 3075-3078); T3 page rewritten from gated stub to scored verdict"
  - item: "Contract: unchanged machinery, PIT, 0.15%/side, split-half, NW-t lag 5, DSR vs trials, window cap 2026-12-18, holdout untouched"
    status: done
    note: "all cells scored via trendline_eval.py machinery; data.end=2026-12-18; no holdout rows scored"

lessons:
  - "strategy-registry.json has hand-formatting that a full json.dumps rewrite destroys — edit surgically (indent=1 + ascii escapes) and validate with json.load, never round-trip the whole file."
  - "god_wiki_pages.py regeneration reverts hand-written page content (e.g. Pit-Liquidity-Premium.wiki) — diff every regenerated .wiki and restore unrelated pages before committing."
  - "Phase-2 scoring of 35 cells over 290-ticker funnel panels takes several minutes — run it once to a file and parse results, don't re-run per inspection."
  - "The phase-1 dispatch failed twice with zero commits; committing early (scorecards first, registry second) would have banked partial progress — land deliverables incrementally."
