# Dispatch outcome — gold-jump-hazard-magnitude-tiers (re-dispatch 2026-12-28)

## What this run did

Verification pass + remainder work. Prior dispatches (2026-12-14/15,
card comms) already shipped: Phase A emp-CDF term-structure grid
(4 thr x up/dn/abs x h1/h5 x usd/thb), Phase B2 216-cell LR/HGB
sweep (emp-CDF wins everywhere; volume-as-feature dead), productized
mid-tier columns (`p_emp_t010/t015`, commit f72fa5b), live-eval/PIT
machinery, and recommendation backtests. The un-shipped spec remainder
was the **volume label-splits** (event-study by volume regime +
mid-move/volume-confirmation interaction) and the
`gc_f_daily_ohlcv.csv` refresh audit.

New artifacts (commit 67a2003 on dispatch branch):

- `experiments/gold-thb-usd-causality/research/jh_volume_tiers.py` —
  rerunnable analysis: loads phaseB2 emp score npy grid + leg frames
  via jump_hazard.py, fresh GC=F volume fetch (Yahoo, eval_vah_daily
  recipe), vol_ratio_d (60d median, >=1000 floor), trailing-126d rank
  tercile regimes (PIT), per-regime lift/Brier, vol-only scorer,
  spearman score~volume, mid-move x regime continuation event study.
- `docs/reports/jh-volume-tiers-2026-12-28.md` — full tables +
  findings + coverage caveat + refresh audit.

## Findings (short)

- emp score is NOT a volume detector: spearman ~±0.05; lift survives
  inside every volume tercile at measurable tiers.
- Volume alone DOES predict jumps (vol_only lift 1.3-1.9 at 1.5/2.5%
  tiers, covered window) but emp ~doubles it — no incremental scorer
  value; confirms Phase B2.
- Mid-move x volume: thin-volume moves revert, heavy-volume ~flat/
  positive — weak directional support for Tony's hypothesis
  (n=30-150/cell, suggestive only; clearest on THB leg).
- Coverage hard limit: Yahoo GC=F volume is garbage pre-~2020
  (<1000 floor passes ~20-40 d/yr 2000-2019, ~250/yr from 2020) ->
  regime splits cover only 2020-10+ (~1560 days). THB >=2.5% tier
  base rate collapsed in-window -> regime lifts there are noise.
- Refresh audit: NOTHING refreshes `gc_f_daily_ohlcv.csv` or
  `~/gold-eval/data/gc_f_daily_vol.csv` (both frozen 2026-12-07);
  collect.py's GC=F fetch is ohlc-only. `paper_trade.vol_ok()` passes
  NaN -> the oos-vol arm has traded UNGATED since ~2026-12-12.
  Follow-up card filed: `gold-gc-f-volume-refresh-wire` (queued).

## How to verify

```
cd experiments/gold-thb-usd-causality
~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
  research/jh_volume_tiers.py \
  --data /home/tony/CascadeProjects/chaba-data/gold-thb-usd-causality/data \
  --out ../../docs/reports/jh-volume-tiers-2026-12-28.md   # from repo root: docs/reports/...
```

Report: `docs/reports/jh-volume-tiers-2026-12-28.md`.
Prior grid: `experiments/gold-thb-usd-causality/research/phaseB2/`
(RESULTS.md + cells.jsonl).

spec_coverage:
  - item: "Raw exceedance labels thr 0.5/1.0/1.5/2.5% x up/dn/abs x h1/h5 x usd/thb legs"
    status: done
    note: "Phase A grid + Phase B2 cells.jsonl (prior dispatches); emp columns live in production CSVs"
  - item: "Vol-standardized evt GPD term-structure for any threshold"
    status: done
    note: "Phase A: evt-GPD structural floor ~1.5-2% found; emp-CDF resolves all tiers (prior dispatch)"
  - item: "Volume feature vol_ratio_d + delta from gc_f_daily_ohlcv.csv (>=1000 floor, NaN pre-2000)"
    status: done
    note: "Phase B2 ABV-vs-AB: dead as LR/HGB feature; re-tested as standalone scorer this run (real but ~2x weaker than emp)"
  - item: "Event-study by volume regime (is the score just a volume detector?)"
    status: done
    note: "jh-volume-tiers report: regime tercile splits + spearman + vol-only scorer; coverage limited to ~2020+ by Yahoo volume quality (documented)"
  - item: "Interaction label 'mid move with volume confirmation' (thin reverts, heavy continues)"
    status: done
    note: "size-band x regime continuation table h1/h5 both legs; weak directional support, small n — flagged suggestive not decision-grade"
  - item: "New tiers use point-in-time / expanding quantiles (avoid q98 full-sample leakage)"
    status: done
    note: "tier labels are fixed thresholds (no quantiles); regime = trailing-126d rank, vol_ratio = rolling median — all PIT"
  - item: "Verify what refreshes gc_f_daily_ohlcv.csv before production use"
    status: done
    note: "nothing refreshes it (or gc_f_daily_vol.csv); both frozen 2026-12-07; oos-vol gate dead ~3wk; follow-up card gold-gc-f-volume-refresh-wire filed"
  - item: "Deliverable: lift/Brier/event-study table per tier per leg + volume-regime splits; observational only"
    status: done
    note: "phaseB2 RESULTS.md/cells.jsonl + docs/reports/jh-volume-tiers-2026-12-28.md; no alert/trading changes made"

lessons:
  - "Yahoo GC=F daily volume is only trustworthy ~2020+ — the >=1000-contract floor passes ~20-40 d/yr before that; any vol-ratio study is a modern-era study, not 35y."
  - "paper_trade.vol_ok() treats NaN vol5 as pass — a stale volume cache silently disables the vol gate with no error; check cache tails before trusting vol-conditioned ledgers."
  - "phaseB2 score npy arrays align positionally to the leg index head — the index only appends, but verify len(npy) <= len(index) and pad NaN for the grown tail."
  - "THB-leg >=2.5% tier base rate collapsed post-2020 (~0.5% h1) — regime-conditional lift there is unmeasurable; check base rates before interpreting small-n lift=0 cells."
