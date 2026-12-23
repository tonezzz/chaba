# Dispatch outcome — signal-geom-regime-overlay (OPS-1716)

Program `edge-exhaust-signal-geometry`. Integration pass: every surviving
signal-geometry feature candidate tested as a regime/vol-conditioning
overlay on the program's existing books.

## What was built

- `experiments/trading-strategy-eval/regime_overlay_features.py` — daily
  feature panel (specE band-energy composite, det_252, vg_h/vg_deg,
  ord_pid→ord_rv IS-fitted rv20 map, mtf_score, TE lagged dxy/xau
  returns) → `docs/reports/edge-exhaust/regime-overlay-features-2026-12-19.csv.gz`
  (22,833 rows; assets set/mai/xau_thb/xauthb/dxy).
- `experiments/trading-strategy-eval/regime_overlay_eval.py` — 80-cell
  eval. All overlay params (tercile edges, IS-worst-tercile pick, rv21
  vol maps, TE tilt slopes) fitted on first 60% of each book's decision
  timeline, frozen, last 40% untouched OOS. Metrics: total ret, CAGR,
  Sharpe, maxDD, turnover, cost drag, NW-t on overlay−base diff split
  IS/OOS, sign-consistency verdict.
- `experiments/gold-thb-usd-causality/live/paper_trade.py` — added
  optional `ext_flat` bool-Series param to `run()` (blocks buys / forces
  sell; default None = unchanged live behavior) so regime gates can be
  replayed through the real gold book.
- `experiments/trading-strategy-eval/multiple_testing_census.py` — added
  `regime-overlay-integration` family (78 variants / 240 runs);
  regenerated `docs/reports/edge-exhaust/multiple-testing-2026-12-19.json`
  → totals 3129 variants / 6096 runs.

## Result — honest negative

`docs/reports/edge-exhaust/regime-overlay-2026-12-19.{md,json}`:

- **sector-mom12** (BoP PIT + EoP robustness, 19 cells each): all
  neutral. No feature overlay beats or hurts the regime6m-gated book.
- **mai-dual-mom** (14 cells): all neutral.
- **gold-overlay** (16 cells): 10 hurts / 6 neutral — every gate and
  most sizing overlays degrade the book (worst: ord_rv volsize
  OOS diff-t=-2.86). The gold book is already mtf_score-conditioned;
  stacking geometry features on top subtracts value.
- **vi-paper** (pit:v1abs + pit:rank, 12 cells): descriptive only
  (n=18 quarterly); specE gate on pit:rank looked positive
  (full 0.72 vs 0.36 base) but is not verdict-grade.

**Zero improves cells across all books.** Consistent with the program
prior: signal-geometry features do not add regime/vol conditioning value
on top of existing books.

Notable: an early version showed `mai-dual-mom / ord_rv / gate` as
"improves" (full 2.14 vs 0.75). That was a 1-day lookahead — close-t
features were applied to the same day's already-earned return. After
decision-aligning features (shift close-t features by 1 day; mtf/TE are
already lagged) and shifting position masks, the effect vanished →
neutral. The committed numbers are the corrected ones.

## How to verify

```
cd <worktree>
experiments/gold-thb-usd-causality/.venv/bin/python \
  experiments/trading-strategy-eval/regime_overlay_eval.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --features docs/reports/edge-exhaust/regime-overlay-features-2026-12-19.csv.gz \
  --vi-json docs/reports/edge-exhaust/vi-th-pit-book-costv2-2026-12-15.json \
  --out /tmp/ro.json --md /tmp/ro.md
# ~12s, 80 cells; diff /tmp/ro.json against the committed artifact
```

Note: `--data` must point at the exec checkout's data dir (gitignored
CSVs are absent from dispatch worktrees). Feature panel rebuild:
`regime_overlay_features.py --data <dir> --out <csv.gz>`.

## Commits

- `b6b572cd71b` feat(edge-exhaust): regime-overlay integration eval (this session)
- `9b20409a58c` compaction auto-commit swept in `paper_trade.py`
  ext_flat + census family + regenerated multiple-testing JSON.

Branch `dispatch/25691219-052701-on-tony-dell-program-parent-ed`, no push.

lessons:
- Daily-book return[t] is earned t-1→t under pos[t-1]: close-t features need shift(1) AND the invested/exposure mask needs shift(1) before conditioning; mtf_score and TE-lagged features are already lagged — never double-shift. A same-close feature→same-day-return pairing manufactured a fake "improves" (ord_rv MAI gate) that vanished after alignment.
- Gold book return space is wealth-diff / xau_thb_bg.shift(1), not raw mtm or wealth pct_change; cost_rt is proportional to 1-bar notional so per-side cost = rate*|dw|*in_pos.
- `next()` takes at most 2 args — pick a canonical base cell with an explicit loop/first-match instead of `next(a, b, c)`.
- vi-paper quarterly overlays: tercile_fit needs min_n≈8 (n=18 obs total) and NW freq=4; mark the book descriptive so weak t-stats can't mint verdicts.
- sector_run size_fn must default w=1.0 (not 0.0) when invested, and net ret should be (1-costf)*(1+gw)-1 with cost interleaved before the gross mark.
