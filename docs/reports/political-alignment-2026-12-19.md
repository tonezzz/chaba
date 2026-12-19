# Political-alignment classification pilot — SET (2026-12-19)

**INTERNAL / RESEARCH ONLY.** Political classification in Thailand is
legally sensitive (lese-majeste / defamation exposure). This report and
`experiments/political-alignment/catalog/cluster-legend.md` stay
in-repo, private. Outputs use neutral `cluster-N` labels; the
provisional side naming lives only in the legend file.

Card: `political-alignment-classification-pilot-58f810` (Tony directive
2026-12-14). Experiment: `experiments/political-alignment/`
(`run_study.py`, `catalog/political-events.csv`, `results/`).

## TL;DR verdicts

| Question | Verdict |
|---|---|
| Do endogenous reaction clusters recover political camps? | **Weakly / not cleanly.** k=2 split (silhouette 0.10, bootstrap stability ~0.58) but the dominant axis is a bipolar *political-event sensitivity* factor (cluster-mean zCAR vectors correlate **−0.93**), not a Thaksin-vs-establishment direction split. Pro/establishment contrast is small (cluster means ±0.15 z). |
| Regime rotation — does the winning-side basket outperform 3–12m forward? | **Not supported.** 5 clean elections: winning-side basket beat loser in only 1/5 at 63td, 3/5 at 126/252td; sign-test p ≥ 0.375, median diffs mixed. Priced within days or noise — no tradeable edge at this n. |
| Event risk — fatter adverse reactions for aligned names? | **Directionally yes, modest.** High-|alignment| tercile: adverse-event mean zCAR −0.27 vs favorable +0.34 (spread −0.62); low-|alignment| tercile spread only −0.08. Spearman(|score|, adverse negativity) ρ=0.27, p=0.016. But high-|score| names also have higher |zCAR| overall (0.79 vs 0.61) — partly mechanical volatility, partly genuine asymmetry. |
| Ownership validation (Form 56-1 / groups.yaml) | **Does not validate camps.** controller_type mixes across both clusters; only royal_establishment members (2) sit in cluster-2. No clean family/owner separation. |
| VI-score interaction | **Deferred** — VI scores are produced by the vi-paper pipeline on tony-dell and are not in the shared data tier. Follow-up card recommended. |

## Method (as specced)

1. **Event calendar** — `catalog/political-events.csv`, 24 events
   2005-02-06 → 2026-03-04: 7 elections, 2 coups, 2 party dissolutions +
   1 nullification + PM removals (court_ruling), PM changes, crises.
   Each tagged `benefit ∈ {pro_thaksin, establishment, mixed}` —
   used ONLY for scoring/tests, never as clustering input.
   Dates verified against EC/Royal Gazette/wire record; the 2006 coup
   maps to the first trading day after the ~3-week SET closure.
2. **Reactions** — universe = top-80 Thai tickers by median turnover
   (2021+) among names listed ≤2007 and still trading (138 eligible;
   `data/universe.csv`). Market model per stock×event: OLS of stock log
   returns on SET-index log returns over [−120,−21] td; CAR = Σ residuals
   over [−1,+3] td. Prices = `tr_close` (split/dividend-adjusted) from
   `set_pit_stocks_tr`; |daily ret|>0.6 flagged (none dominated results).
   15 additional liquid post-2007 names (GULF, TTB, GPSC, IVL, MTC,
   BGRIM, PTTGC, WHA, JMART, DOHOME, BEM, AWC, OR, TIDLOR, SAWAD)
   computed as watchlist — too few early events to cluster.
3. **Clustering** — per-event cross-sectional z-scores; pairwise
   Pearson correlation distance (≥10 shared events); average-linkage
   hierarchical; k chosen by silhouette (k=2, s=0.10 — weak);
   stability = 200 bootstrap event-resamples, mean co-association
   0.57/0.59.
4. **Tests** — regime rotation on 5 clean elections (2005, 2007, 2011,
   2019, 2026; 2014-nullified and 2023-mixed handled separately);
   EW basket forward returns 63/126/252 td; event-risk terciles on
   |alignment score| = |mean zCAR(pro-benefit events) − mean
   zCAR(establishment-benefit events)|.

## Results detail

### Cluster structure

k=2: cluster-1 (39 names, mean alignment +0.15) vs cluster-2 (41,
−0.15). k=3/4/5 silhouettes lower (0.073/0.084/0.088). The two
cluster-mean reaction vectors correlate **−0.93**: the split is
primarily "rallies vs sells off on political-event days" — a
*political-beta sign* axis — with only a weak directional
(pro/establishment) component. Sector texture: cluster-1 skews
property/transport/energy; cluster-2 skews banking/communications/
construction-materials — consistent with a domestic-cyclical vs
financial/defensive read more than a clean camp map.

Watchlist spot-checks (alignment score, same contrast): OR +1.82,
SAWAD +0.90, TTB +0.50, TIDLOR +0.46, GPSC +0.43 (positive side);
JMART −0.98, DOHOME −0.86, IVL −0.43, BGRIM −0.35 (negative side);
GULF +0.12 (reported pro-Thaksin — direction consistent, magnitude
weak). Scores ≠ cluster labels; see `data/alignment_scores.csv` for
core names.

### Regime rotation (test a)

`results/regime_rotation.csv`. Winning-side basket = the extreme
cluster whose alignment sign matches the winner's benefit tag.

| election | winner side | diff63 | diff126 | diff252 |
|---|---|---|---|---|
| 2005-02 | pro_thaksin | −0.135 | −0.197 | −0.202 |
| 2007-12 | establishment | −0.026 | +0.074 | +0.068 |
| 2011-07 | pro_thaksin | −0.032 | −0.044 | −0.075 |
| 2019-03 | establishment | +0.047 | +0.063 | +0.152 |
| 2026-02 | establishment | −0.028 | +0.019 | +0.078 |

Sign test p = 0.375 (63td) / 1.0 (126, 252td). **No forward edge** —
any alignment premium is arbitraged within the event window, or the
clusters don't measure the right thing. n=5 elections is tiny; treat
as "no evidence of edge", not proof of absence.

### Event risk (test b)

`results/event_risk.json`. |alignment|-tercile comparison:

| tercile | n | adverse zCAR | favorable zCAR | adv−fav | mean \|zCAR\| |
|---|---|---|---|---|---|
| high | 27 | −0.273 | +0.343 | −0.616 | 0.789 |
| mid | 26 | −0.090 | +0.176 | −0.266 | 0.674 |
| low | 27 | −0.114 | −0.038 | −0.077 | 0.605 |

High-alignment names react ~3–8× more than low-alignment names on
both favorable AND adverse political events — consistent with the
politically-connected-firms literature (Bunkanawan/Joos-style
Thailand evidence) that connected firms re-rate on regime events.
The adverse/favorable asymmetry is real but modest; part of the
effect is that |score| also proxies overall political beta.

### Ownership validation (method 2)

`results/ownership_crosstab.csv`, `cluster_groups.json`. groups.yaml
(filing-verified controllers) does NOT separate the clusters:
controller_type counts are similar across cluster-1/2 (family
conglomerate 8/9, state 5/5, founder 5/2, widely_held 5/2,
royal_establishment 0/2, foreign 3/2). Top groups per cluster are
diffuse (ptt appears in both). Conclusion: either the reaction
clusters are not ownership-driven, or 24 events × 80 names is too
thin to see it. Coarse owner-family tags per stock were feasible
(groups.yaml already carries them) but did not validate camps.

### News co-mention (method 3)

Not attempted — Thai-language political NLP is a v2 item per spec.
The news-candidates pool exists (`fdi-sector-impact` tier data) but
co-mention frequency without alignment labels adds little over the
reaction signal.

## Honest-power note

24 events × 80 stocks, ~5 clean elections, k=2 silhouette 0.10,
bootstrap stability ~0.58. Everything here is **hypothesis-grade**:
the clusters are Bayesian hints, not classifications. The strongest
surviving signal is the *existence* of a political-event sensitivity
factor with adverse-side asymmetry — useful as a risk flag input
(e.g., "this name historically sells off on adverse rulings"), not
as a directional alpha signal.

## Artifacts

- `experiments/political-alignment/catalog/political-events.csv` —
  event calendar (24 events, benefit tags, confidence, notes)
- `experiments/political-alignment/catalog/cluster-legend.md` —
  INTERNAL side mapping + caveats
- `experiments/political-alignment/results/reaction_matrix.csv` —
  event × ticker CARs (−1,+3 td) — committed
- `experiments/political-alignment/results/reaction_matrix_p1.csv` —
  same for [−1,+1] robustness window
- `experiments/political-alignment/results/clusters.csv` —
  cluster assignments (core + watch)
- `experiments/political-alignment/results/cluster_stability.json` —
  silhouettes + bootstrap co-association
- `experiments/political-alignment/results/regime_rotation.csv` —
  per-election basket forward returns
- `experiments/political-alignment/results/event_risk.json`,
  `ownership_crosstab.csv`, `sector_crosstab.csv`,
  `cluster_groups.json`, `results.json`
- `experiments/political-alignment/data/` — gitignored
  intermediates (universe.csv, car_long.csv, alignment_scores.csv,
  event_risk_scores.csv)

Reproduce: `cd experiments/political-alignment && python3 run_study.py`
(reads `$DATA_DIR/gold-thb-usd-causality/data`, ~5 min).

## Suggested follow-ups (for cards, not done here)

1. **VI interaction** — join cluster/alignment scores with vi-paper
   scores once accessible (tony-dell exec checkout); test whether
   political alignment explains inverted-sector behavior.
2. **Denser event set** — add 2001/2006-nullification/2014-election
   events and local-election cycles; more events → stabler clusters.
3. **Ownership deep-dive** — EC donation disclosures + Form 56-1
   board cross-membership vs MP lists (the enrichment path already
   noted in political-exposure.yaml).
4. **News co-mention v2** — Thai NLP or English-wire coverage of SET
   names; use for refinement only.
5. **Cross-country** — later card per spec (US sector reactions to
   elections are well-documented).
