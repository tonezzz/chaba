# Dispatch outcome — signal-geom-ordinal-grammar (OPS-2578)

## What happened

Card asked for a SAX/n-gram ordinal screen over SET, XAU-THB, MAI, DXY
(n∈{3,4,5}, alphabet {3,4,5}), forward 1/5/20d returns + 20d realized
vol vs unconditional, BH-FDR + holdout, report in
`docs/reports/edge-exhaust/`.

A prior free-lane session (~21:05) had already run the screen but its
artifacts were stranded in `/tmp/ordinal-grammar-out/` and the run had
a bug: the target loop computed ret20 twice and never evaluated the
rv20 (realized-vol) leg — 1,199 duplicate rows, zero vol results.

This session ported the script into the repo, fixed the bug, added a
pooled-across-(a,n) BH-FDR pass (stricter multiple-testing read) and a
Markov grammar dump (top patterns → P(next letter)), reran the full
grid (4,809 cells, ~1 min on the gold-lab venv), and wrote the report.

## Deliverables (committed on dispatch branch)

- `experiments/trading-strategy-eval/ordinal_grammar.py` — the screen
- `docs/reports/edge-exhaust/ordinal-grammar-2026-12-15.md` — report
- `docs/reports/edge-exhaust/ordinal-grammar-2026-12-15.json` — all
  4,809 cells
- `docs/reports/edge-exhaust/ordinal-grammar-grid-2026-12-15.csv.gz` —
  tabular grid
- `docs/reports/edge-exhaust/ordinal-grammar-grammar-2026-12-15.json` —
  learned top-pattern successor distributions
- `docs/reports/edge-exhaust/ordinal-grammar-summary-2026-12-15.json`

## Result headline

- **rv20 vol leg — PASS** on SET/MAI/DXY: quiet ordinal patterns
  (`111`,`1111`,`11111`) → −17% to −33% relative forward vol;
  whipsaw/down-streak patterns (`020`,`200`,`000`,`100`) → higher vol.
  37/31/5 pooled-FDR+holdout-consistent cells. This is vol clustering
  in vocabulary form — cheap regime labels, not new information.
- **Returns — only MAI**: downside-ordinal endings (`100`,`011`,
  `001`,`020`,`010`) predict −1.4% to −2.9% over 20d, pooled-FDR +
  holdout-consistent, negative in 19/24 years; upside patterns
  (`221`,`211`) give +0.2–0.27%/d and +0.5–0.66%/5d but no 20d edge.
- **SET/DXY/XAU-THB returns and XAU-THB vol — FAIL** (nothing survives
  pooled FDR + holdout).
- Letter-level Markov successors are near-flat — predictive content is
  in n≥3 paths only.

## How to verify

```bash
experiments/gold-thb-usd-causality/.venv/bin/python \
  experiments/trading-strategy-eval/ordinal_grammar.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out /tmp/og-verify
# diff /tmp/og-verify/ordinal-grammar-summary.json against
# docs/reports/edge-exhaust/ordinal-grammar-summary-2026-12-15.json
```

Not pushed (dispatch rule); merge-sweep lands the branch.

lessons:
- Prior free-lane run left artifacts only in /tmp — always re-derive or port into the worktree; /tmp does not survive and is invisible to the merge.
- Loop `for h in H_LIST + [RV_H]` with `h in H_LIST` dispatch silently double-computed ret20 and skipped rv20 — when a target list mixes kinds, use explicit (name, kind, param) tuples.
- pandas reads pattern strings with leading zeros as int64 — always `dtype={'pattern': str}` (or keep strings) when analyzing the grid; `011` ≠ `11`.
- `df['count']` collides with Series.count — bracket-access `r['count']` in row loops.
