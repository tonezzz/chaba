# Dispatch outcome — edge-exhaust-mai-ordinal-basket (OPS-2622)

## What was done

Ran the OPS-2562 tradable-basket sim (PIT SET100−SET50 EW, BoP
month-end membership via `set_constituents.members_on`, liveness
≤45d, turnover ≥25M THB/day, TR `tr_close` prices) with signals
computed on MAI daily returns exactly as `ordinal_grammar.py`
(a=3, trailing-252d z-buckets, newest-first patterns). Cost model =
cost-model-v2 per-name panel (rebuilt locally — the gitignored
`data/cost-model-v2/` artifact had been cleaned with its worktree;
rebuild is deterministic and medians match the committed report).

New code: `experiments/trading-strategy-eval/mai_ordinal_basket.py`.
Deliverables: `docs/reports/edge-exhaust/mai-ordinal-basket-2026-12-15.{md,json}`,
trail `docs/ssot/jobs/experiments/2026-12-15-mai-ordinal-basket.yml`.
Committed on the dispatch branch (4aeb3b10499); not pushed.

## Result

- Replication verified: `'100'` fwd-20d excess −2.78% vs grid −2.86%;
  canonical dual-mom on MAI +75.09% exact; MAI buy-hold −59.9% matches
  OPS-2562.
- **Phenomenon A ('100' → FLAT 20d): survives-basket.** @1x cost
  +182.1%/SR 0.80/maxDD −31.4% vs always-long +7.6%/0.13 and
  dual-mom-map +18.6%/0.25; @2x still +135.8%/0.67. Flat windows
  contain −67.3% cumulative basket return vs +237.5% invested —
  crash-continuation avoidance, broad-based (8/11 yrs beat
  always-long). Caveat: same-regime in-sample transfer; needs a
  forward OOS book before any promotion claim.
- **Phenomenon B ('2' runs → LONG 1–5d): cost-dead.** Gross basket
  timing adds value (+53.6–95.4% vs +10.3% always-long gross) but
  22–46× turnover/yr through the per-name panel → all horizons
  negative @1x (drag 53–108pp).

## How to verify

```bash
V=~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python
$V experiments/trading-strategy-eval/mai_ordinal_basket.py \
  --lab ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality \
  --cost-panel data/cost-model-v2 \
  --out docs/reports/edge-exhaust/mai-ordinal-basket-2026-12-15.json
```

Report: `docs/reports/edge-exhaust/mai-ordinal-basket-2026-12-15.md`.

lessons:
- ordinal_grammar.py was never committed — the OPS-2578 screen ran
  in-session and left the script + artifacts in /tmp and
  ~/set-eval/paper only. For "exactly as X.py" specs, search /tmp and
  ~/.local/share/devin session summaries before reimplementing.
- Pattern strings in ordinal-grammar-grid.csv are newest-first;
  pandas reads them as ints (leading zeros dropped) — zfill(n) before
  matching, and '100' = let[t]=1,let[t-1]=0,let[t-2]=0.
- TR panels (set_pit_stocks_tr) carry both raw close+volume AND
  tr_close: use tr_close for returns but raw close*volume for the
  turnover/liquidity floor.
- cost-model-v2's cost_panel.pkl is gitignored and dies with its
  dispatch worktree — rebuild via cost_model_v2.py --out before
  assuming it's gone for good (~2 min on tony-dell).
- The OPS-2562 basket convention zeroes month-end days themselves
  (cohort covers strictly-between days) — replicate or your numbers
  won't match mai_tradable.py.
