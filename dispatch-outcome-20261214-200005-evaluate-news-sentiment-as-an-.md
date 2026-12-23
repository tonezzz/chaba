# Dispatch outcome — god-news-event-overlay (attempt 2)

## What was done

Evaluated news-sentiment as an **overlay/gate** (not signal) per the
card spec, on the GDELT timeline-tone backfill series
(`news_sentiment_{xau,thb,set}_hist.csv`, 2021-01→2026-12, ~1400-2100
covered days/asset) against xau/thb/set/mai prices, MAI dual-mom, and
sector-mom12. Prior card `sentiment-backfill-backtest` (OPS-2290) had
already answered the directional-signal question; this run covered the
three NEW tests:

- **(a) vol regime** — extreme/bearish sentiment → forward realized
  vol: **weak-positive**. xau bottom-decile-vs-trailing-year → +20-25%
  fwd vol (p≤1e-5, ~84 episodes, symmetric top-decile → −7% vol;
  independently re-verified); set abs_neg10 → +17-35% (p≤0.005, 33
  episodes); thb relative states +6-10% (abs tail inverts, n=12 —
  noise); mai null.
- **(b) divergence → reversal** — mixed: thb resolves toward
  sentiment both directions (p~0.001, ~80-130 episodes); mai up_bear
  strong (−0.8% vs +1.2% h21, p≈4e-4, 66ep); set null; xau untestable
  (construct never goes ≤0).
- **(c) gates** — MAI dual-mom covered window: F_sentgate.10 hurts
  (−7.7pp, replicates prior collapse); tail-only veto neutral;
  `divgate_sent_nonneg` +7.6pp ret/+3.7pp maxDD/sharpe 0.95 — only
  positive but post-hoc single variant (18 trades); size_sent wash.
  sector-mom12: SET sentiment too smooth — gate binds 2-6/263 months,
  doesn't help → null.

**Verdict: context-only.** No God status, no registry change, nothing
wired into live strategies. Sentiment stays a context surface
(market page/wiki digest). Two hypotheses carried forward for the
~2027-01 live-construct re-test (already queued by the backfill
card): vol-regime sizing for gold, MAI/THB divergence reversal.

## Files changed (all new, committed on dispatch branch)

- `experiments/gold-thb-usd-causality/research/sentiment_overlay_eval.py`
  — the eval (A/B/C tests; imports set_backtest/set_sector_rotation/
  set_sector_paper machinery; ran on tony-dell exec venv via scratch
  copy at `~/sent-overlay-eval/` because worktree data/ is gitignored).
- `docs/reports/news-sentiment-overlay-eval-2026-12-14.md` — report.
- `docs/reports/news-sentiment-overlay-eval-2026-12-14.json` — raw
  results (30KB).
- `docs/ssot/jobs/lab/2026-12-14-news-sentiment-overlay-eval.yml` —
  decision record.

## How to verify

- Re-run: copy `research/{set_backtest,set_sector_rotation,
  sentiment_overlay_eval}.py` + `live/{set_constituents,
  set_factor_paper,set_sector_paper}.py` into a scratch dir on
  tony-dell preserving research/+live/ layout, then
  `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python
  research/sentiment_overlay_eval.py --data
  ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data`
  (script docstring has the exact recipe; ~4 min runtime).
- Spot-check: xau rel_low10 h21 fwd-vol 0.0113 vs 0.0089 rest was
  reproduced with an independent pandas one-liner.
- C1 cross-check: D_dual_mom +60.3% / E_buy_hold −39.4% on the covered
  window vs OPS-2290's +56.4% / −39.4% — same ballpark (small drift
  from n_headlines==0 masking + refreshed prices).

lessons:
- set_backtest.simulate() returns keys ret/cagr/maxdd (fractions), NOT
  ret_pct/maxdd_pct — normalize before comparing to perf()-style dicts.
- GDELT hist sentiment rows with n_headlines==0 carry score=0.0 —
  "no coverage" masquerades as neutral; mask them before ffill or the
  construct silently invents ~30 neutral days per series.
- The xau GDELT-tone series never goes ≤ −0.10 (bullish-skewed,
  mean +0.20): absolute "extreme negative" tests are vacuous for gold —
  use trailing-window relative states (bottom-decile / z<−1) there.
- sector-mom12's monthly frequency can't see a smooth trailing-7d
  sentiment series — the gate bound only 2-6 months in 21 years;
  overlay evals must match signal horizon to feature smoothness.
- tony-dell exec checkout role=exec blocks commits but is the right
  place to RUN lab evals (venv + gitignored data); copy scripts to a
  scratch dir (~/sent-overlay-eval/) rather than writing into the live
  checkout's research/.
