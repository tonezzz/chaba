# Dispatch outcome — lab-breadth-factor-sweep (2026-12-19)

## What was done

Ran the pre-registered 6-hypothesis market-breadth / interaction
sweep (card `lab-breadth-factor-sweep`, OPS-2703) on the three new
OPS-2670 datasets. Pre-registration `research/breadth_sweep.yml`
committed BEFORE scoring (`389a5c190e3`); scorer
`experiments/fdi-sector-impact/research/breadth_sweep.py` (~730
lines) reuses the anomaly_sweep era-matched anchor-placebo machinery.
Full run B=2000, seed=7. Data wiring: breadth + BOT + market-stats
CSVs regenerated in-worktree; `set_pit_stocks{,_tr}` symlinked from
`$DATA_DIR/gold-thb-usd-causality/data/` (read-only tier).

## Results

- **Survivors (screening stage, index-level timing):**
  - B2a A/D divergence-top (near52w & nb10<0): −0.74%/21d fwd
    excess, t=−5.27, p=0.005, era-consistent.
  - B2b catch-up mirror (dist52<−10% & flat & nb10>0): +0.93%/21d,
    p=0.0005, era-consistent.
  - Honest caveat recorded: episode-start robustness weaker
    (p=0.38 / 0.068) — daily-state p-values biased by within-episode
    autocorrelation; needs non-overlapping re-test pre-promotion.
- **NULLs:** B1 breadth thrust (nominal F5 p≈0.03 but era sign-flip);
  B3 contrarian extremes (pooled p=0.67; tail-hi actually +1.44%/21d
  continuation — post-hoc, noted for possible fresh pre-reg);
  B4 turnover-value regime (p=0.022 two-sided but era-flip);
  B6 BOT rate-regime × momentum (all 3 contrasts p>0.40).
- **Headline (done-when):** TOM overlay on the H2 52w-high sim is a
  KILL — delta-Sharpe tom3_net **−1.696**, tom4_net **−1.349**,
  tom4_gross −0.210 (best case), vs V0 Sharpe 1.308 reproduced
  (gauntlet 1.31). Index-level calendar effects do not transfer to
  stock-selection books.

## Deliverables (commit `0a45431a443`, dispatch branch, NOT pushed)

- `research/breadth_sweep.yml` (pre-reg, committed pre-scoring)
- `experiments/fdi-sector-impact/research/breadth_sweep.py`
- `docs/reports/breadth-sweep-2026-12-19.md` — full scorecard
- `docs/ssot/idea-register.yml` — new `set-breadth-divergence-timing`
  entry + findings on `set-index-calendar-timing` (B5 KILL) and
  `set-52w-high-momentum` (B6 NULL) + `breadth-sweep` experiment count
- `docs/ssot/jobs/lab/2026-12-19-breadth-sweep.yml` — trail
- `experiments/fdi-sector-impact/data/breadth_sweep_summary.json`
  (gitignored machine output)

## Verify

```bash
.venv/bin/python experiments/fdi-sector-impact/research/breadth_sweep.py
# scoped: --only B1,B2,B3 / B4 / B5,B6 ; --quick = B=400 smoke
```

Card comms posted with the same summary.

lessons:
- `np.median` cannot reduce numpy datetime64 arrays — use pandas `.median()` for era-split dates in sweep code.
- Daily-state event studies on persistent regimes badly overstate significance — always run the episode-start variant before believing a p_placebo; here B2a went p=0.005 -> p=0.38.
- Index-level calendar effects (TOM +0.44%/4d) do NOT transfer to stock-selection books — compression to the window forfeits the cross-sectional edge and doubles turnover.
- `set_market_stats_monthly.csv` history is only ~15 points (current-year rows + yearly totals); panel-derived volume×close is the workable TV series (rank-corr 0.997 vs official).
- BOT BTWS tables lag ~4 months and silently fall back to a default view if To exceeds the published frontier — probe the default view first.
