# Dispatch outcome — lab-set-microstructure-study

**Date:** 2026-12-19 · **Worktree:** dispatch-wt-20261219-091820-tony-approved-pivot-chat-2026-
**Card:** lab-set-microstructure-study · **Result:** DONE — 1 survivor (low-vol anomaly), rest NULL/deferred

## What was done

Scored 20 factor variants across two universes with a monthly-rebalance
backtest engine (0.35%/side costs, month-end close, EW basket,
TR-adjusted delisting handling, 45d liveness gate, |ret|>35% scrub),
each scored against 500 structure-preserving random-basket placebos
(same eligible set per era) with era splits E1 2001-10 / E2 2011-18 /
E3 2019-2026:

- **pit** (primary, honest): `set_pit_stocks_tr`, 290 tickers,
  total-return adjusted, delisted names included — rsynced from
  tony-dell's gold-lab data dir into the worktree's relative-path
  location.
- **fdi** (card-specced): `set_stocks`, 82 tickers, current
  constituents only — kept as the survivorship demonstration.
- Margin-pledged per-security panel regenerated via
  `fetch_set_margin_accounts.py --backfill --by-security` (216 months,
  84,513 rows) after prior probe's gitignored CSVs were gone.
- Short-interest deferred per spec (browser-gated API, ~6mo depth).

## What was found

- **LOW-VOL ANOMALY CONFIRMED** — `lowvol_quintile` (Parkinson 63d,
  bottom-quintile): **+702.7pp excess vs SET50** full window
  (strat +1154.6% vs bench +451.9%, Sharpe 0.97, maxDD −46.7%),
  **positive in all three eras** (+253.1/+25.5/+18.5pp),
  **p_beat = 0/500 vs placebo in every era**. Survives liquidity
  floors: **+532pp @ ≥50M THB/day** (p=0.0) and **+293pp @ ≥100M
  THB/day** (p=0.0) — rules out the stale-price/microcap trap that
  killed the god-pit liquidity premium. Mirror `highvol_decile`
  −538.7pp (worse than 100% of randoms); `rangevol_lo_decile`
  +256.1pp p=0.0 confirms the factor isn't Parkinson-specific.
- **Amihud NULL/era-decayed** — hi-quintile +162.7pp full but
  E1-concentrated (+198.5; E2 −8.4, E3 −5.6 = OPS-0133 decay pattern).
  hi-decile negative. lo-decile E3-only significance is a
  size/liquidity proxy, not the pre-registered direction.
- **Margin-pledged NULL** both directions (2019-08+ only feasible
  window; pre-2019 files are Top-50-only truncated cross-section).
- **Survivorship demonstrated**: on fdi universe Amihud shows
  +2,474/+3,315pp and highvol +3,879pp "p=0.0" — pure
  current-constituents illusion; lowvol is NULL there (−88/−199pp),
  i.e. the real effect lives outside index membership.
- 20 scored variants, Bonferroni α≈0.005 — only lowvol quintile +
  floor variants survive.

## Files (all untracked in worktree, ready for merge — zero-commit finish)

- `experiments/fdi-sector-impact/research/microstructure_factor_study.py` — engine + all variants
- `experiments/fdi-sector-impact/research/microstructure_ew_bench.py` — EW benchmark
- `docs/reports/set-microstructure-study-2026-12-19.md` — full report
- `docs/reports/set-microstructure-study-2026-12-19/` — 61 artifact files (merged summary.json, ledgers, turnover, picks, EW benches; 6MB)
- `docs/ssot/jobs/lab/2026-12-19-set-microstructure-study.yml` — trail

## How to verify

```bash
cd experiments/fdi-sector-impact
/tmp/micro-venv/bin/python research/microstructure_factor_study.py \
  --universes pit --only pit/lowvol_quintile,pit/lowvol_quintile_liq50m,pit/lowvol_quintile_liq100m \
  --placebo 200 --out /tmp/verify_study
# compare excess_pp/p_beat vs docs/reports/set-microstructure-study-2026-12-19/summary.json
```

Note: pit data resolves via `../gold-thb-usd-causality/data/` relative
to `experiments/fdi-sector-impact/` — in this worktree that path was
satisfied by rsyncing the needed CSVs (see git status: data/ is
gitignored, dirs stay local).

## Caveats stated in report

- Vol vs size/sector/quality not disentangled (needs double-sort
  follow-up card); picks are 73% non-index members.
- Lowvol is return-enhancement not defense (Sharpe 0.97, maxDD −47%).
- Cost model 0.35%/side may understate thin-name cost; liquidity
  floors bound but don't eliminate this.
- Era p-values use one-sided p_beat vs random-basket placebo;
  Bonferroni over 20 variants disclosed.

## Recommended next cards

1. vol × size/sector double-sort — is lowvol vol per se or a proxy?
2. Capacity check at realistic book size (floors already bound it).
3. (optional) short-sale collector card if Tony wants the series
   accruing for a future retest.

lessons:
- Dispatch worktrees lack BOTH `experiments/fdi-sector-impact/data/set_stocks/` (idc03) AND the PIT `set_pit_stocks*` dirs (tony-dell gold-lab checkout) — rsync whichever universes the card needs before running; data/ is gitignored so nothing shows in git status.
- Prior probe's `set_margin_pledged_by_security.csv` was gitignored and gone — regenerate with `fetch_set_margin_accounts.py --backfill --by-security` (216mo, 84k rows) before assuming it exists.
- set_stocks (current constituents) systematically flatters every tail factor — always run the pit universe as primary and treat fdi numbers as survivorship upper bounds.
- For characteristic-sorted baskets, random-K-basket placebos per era (same eligible set) are the decisive null — EW-universe mean is moonshot-skewed (median stock ≈ −91%) and overstates the hurdle.
- Python env: system python3 has no pandas on tony-omen; `/tmp/micro-venv` (py3.14+pandas) or gold-lab `.venv` on tony-dell works.
