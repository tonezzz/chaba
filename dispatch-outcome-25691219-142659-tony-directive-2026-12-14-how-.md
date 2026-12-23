# Dispatch outcome — political-alignment-classification-pilot-58f810

Card: `political-alignment-classification-pilot-58f810`. Worktree
`dispatch-wt-25691219-142659-tony-directive-2026-12-14-how-`, branch
`dispatch/25691219-142659-tony-directive-2026-12-14-how-`. One commit
`5fc287e6afd` — no push, no deploy. Prior failures were lane-profile
admission refusals on idc02/opencode, not work failures; this run is
the first actual execution.

## What was built

`experiments/political-alignment/` — full pilot per card spec:

- `catalog/political-events.csv` — 24 curated Thai political events
  2005-02-06 → 2026-03-04 (7 elections, 2 coups, court rulings,
  dissolutions, PM changes, crises) with `benefit` tags
  (pro_thaksin/establishment/mixed), confidence, notes. Dates verified
  (EC/RG/wire; 2005-02-06 TRT landslide and 2026-02-08 Bhumjaithai win
  confirmed via web).
- `run_study.py` — universe = top-80 by median turnover among names
  listed ≤2007 still trading (138 eligible) + 15-name watchlist
  (GULF, TTB, GPSC, IVL, MTC, BGRIM, PTTGC, WHA, JMART, DOHOME, BEM,
  AWC, OR, TIDLOR, SAWAD). Market-model CARs (OLS vs SET index,
  est window [−120,−21]td, event window [−1,+3]td) on `tr_close`
  (split-adjusted) from `$DATA_DIR/gold-thb-usd-causality/data/
  set_pit_stocks_tr`. Hierarchical clustering (correlation distance,
  average linkage, k by silhouette, 200× event bootstrap stability).
- `results/` committed: `reaction_matrix.csv` (+`_p1` robustness),
  `clusters.csv`, `cluster_stability.json`, `regime_rotation.csv`,
  `event_risk.json`, `ownership_crosstab.csv`, `sector_crosstab.csv`,
  `cluster_groups.json`, `results.json`.
- `catalog/cluster-legend.md` — INTERNAL-only provisional side naming
  + caveats (neutral cluster-N labels everywhere else).
- `docs/reports/political-alignment-2026-12-19.{md,json}` — full report.

## Verdicts

- **Clusters:** k=2 split found, but the dominant axis is a bipolar
  political-event *sensitivity* factor — cluster-mean zCAR vectors
  correlate −0.93; pro/establishment contrast weak (±0.15 z).
  Silhouette 0.10, bootstrap stability ~0.58 → hypothesis-grade.
- **Regime rotation:** NOT supported. Winning-side basket beat loser
  1/5 at 63td, 3/5 at 126/252td; sign-test p ≥ 0.375. No forward edge.
- **Event risk:** directional support — high-|alignment| tercile
  adverse-vs-favorable spread −0.62 vs −0.08 (low tercile); they also
  have higher |zCAR| overall (0.79 vs 0.61), so partly mechanical.
  Spearman ρ=0.27, p=0.016.
- **Ownership validation:** attempted via groups.yaml
  (filing-verified controllers) — does NOT separate clusters
  (controller_type mixes; only royal_establishment×2 in cluster-2).
- **News co-mention:** not attempted (v2 per spec).
- **VI interaction:** deferred — VI scores not in shared data tier;
  follow-up card OPS-2676 `political-alignment-vi-interaction-join`
  filed in backlog.

## How to verify

```
cd experiments/political-alignment && python3 run_study.py   # ~5 min
```
Reads `$DATA_DIR/gold-thb-usd-causality/data` (read-only tier);
outputs `data/` (gitignored) + `results/` (committed). Report:
`docs/reports/political-alignment-2026-12-19.md`.

## Notes for merger

- `experiments/political-alignment/data/` is gitignored (intermediates
  only); all deliverable matrices/clusters are under `results/`.
- Report + legend carry internal-only political labels — do not
  publish externally (lese-majeste sensitivity, per card constraint).

lessons:
- set_pit_stocks_tr `tr_close` is the right price series for multi-decade SET event studies — split-adjusted, unlike raw `set_pit_stocks` close (geopolitical-risk-events hit the unadjusted-split trap).
- Endogenous political-event clusters on ~20 events mostly recover a bipolar "event-sensitivity" axis (cluster-mean corr −0.93), not directional camp alignment — check cluster-mean vector correlation before claiming camp structure.
- CSV catalogs: commas inside parenthetical labels break pandas read_csv — keep notes comma-free or quote fields.
- VI scores are NOT in the shared data tier (vi-paper pipeline on tony-dell) — cross-experiment joins need a pull step, not a tier path.
