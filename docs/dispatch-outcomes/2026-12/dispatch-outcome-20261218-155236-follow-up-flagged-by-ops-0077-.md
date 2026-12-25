# Dispatch outcome — lab-event-window-fade-study

**Verdict: NOT TRADEABLE** — the OPS-0077 adverse-selection finding
replicates from the short/fade side but does not convert to P&L under
TH constraints and the ~0.7% RT + borrow cost stack.

## What was done

- Extended `experiments/fdi-sector-impact/backtest.py` (additive):
  `direction: short` (hypothetical sell-short/buy-to-cover; open leg
  comm+spread, cover leg comm+spread+STT, borrow 1%/yr prorated via
  `--borrow-apr`) and `direction: avoid` (always-long basket flat
  during merged (t−5, t0+5] stretches; per-window edge vs buy-and-hold;
  basket-BH Sharpe/total comparison fields added).
- New `experiments/fdi-sector-impact/research/avoid_overlay.py`:
  pooled union-of-4-TH-classes avoid overlay per basket with 200-draw
  era-matched placebo (same anchor-pool design + exclusion tiers as
  OPS-0077, tiers recorded per basket×class).
- Pre-registered `research/backtest_rules_fade.yml`: 50 rules
  (4 TH classes × 5 baskets × {short,avoid} + 10 fomc→TH secondary),
  committed before scoring.
- Bootstrapped the gitignored price data in-worktree: siamchart full
  EOD archive (87 tickers through 2026-12-17) +
  `moc_trade_releases.csv` (58 rows).
- Report: `docs/reports/2026-12-18-event-window-fade-backtest.md`.
- idea-register: new `event-window-fade` entry, stage `verdict-dead`
  (validated via scripts/idea-status.py).
- Card comms posted with verdict; no board request needed (spec's
  decision points resolved by the data: no overlay card proposed).

## Key results

- Leg (a): 3/50 nominal survivors — all `set_index_review` n=10,
  p_beat 0.079–0.087, fail Bonferroni (α=0.002); edge carried by two
  selloff windows, not event-specific.
- Adverse selection is RELATIVE not absolute: pooled 4-class window
  gross ≈ breakeven (SET −0.26%, ops −0.61%, autos/electronics/petrochem
  positive) while same-era placebo windows drifted strongly positive.
- Leg (b): pooled avoid-overlay best ΔSharpe = +0.004 (operations) vs
  +0.1 gate → no calendar-overlay card. Per-window avoid edges
  −0.09% to −1.20%.
- TH expressibility: BCAP SET50 inverse ETFs (1I01BSET50 −1X,
  2I01BSET50 −2X) live since 2025-09-26; SET short-sale rules cover
  SET100/ETF/DR — but only SET50 TRI expressible, windows sub-cost.

## How to verify

```bash
cd experiments/fdi-sector-impact
.venv/bin/python backtest.py --rules research/backtest_rules_fade.yml \
    --placebo 200 --boot 2000 --seed 7 --borrow-apr 0.01 --out bt_fade
.venv/bin/python research/avoid_overlay.py --draws 200 --seed 7
```

Outputs land in gitignored `data/bt_fade_*` and
`data/avoid_overlay_*`; the committed report carries the full 50-rule
table and overlay table.

lessons:
- "Adverse selection vs placebo" ≠ tradeable edge: when the era has
  strong unconditional drift, event windows can underperform random
  windows while still being ~flat-to-positive absolute — always report
  the absolute window mean next to p_beat or the fade/avoid legs look
  alive when they aren't.
- Mirror check validates direction plumbing for free: a long rule with
  p_beat≈1.0 must have its short twin at p_beat≈0.0 on the same
  windows — cheap assertion to include in any two-sided harness.
- Per-window mean edge and equity-curve total can disagree in sign
  (crash-skew convexity): moc×electronics avoid windows held 16
  sub-−5% days → +2340% vs +1817% total but ΔSharpe only +0.02. Report
  Sharpe-delta as primary, total as secondary, and say why.
- Dispatch worktrees lack gitignored experiment data — but
  fetch_set_archive.py bootstrap (siamchart ~102MB + harvest) runs
  fine headless in ~15min; check /tmp for cached zips first.
- TH shorting is no longer "none": BCAP SET50 inverse ETFs
  (1I01BSET50/2I01BSET50) trade since 2025-09-26 and SET short-sale
  rules cover SET100/ETF/DR — but coverage is SET50-TRI-only, so
  sector-basket fades stay unexpressible regardless of signal.
