# Dispatch outcome — lab-spectral-stability-probe-set50-gold (attempt 2)

## What was done

Computed FFT periodograms of daily simple returns (Hann taper, demeaned,
variance-share normalized) on three legs: SET50 index (`set50.csv`,
2001-09→2026-12, n=5,817 returns), gold-THB long
(`xau_usd_spliced` × `usd_thb_extended`, 1991→2026-12, n=8,117) and
gold-THB clean (`xau_usd` × `usd_thb` GC=F-revised, 2014→2026-12,
n=3,152). Top-5 peaks, band power concentration vs flat-spectrum
expectation, white-noise exceedance probabilities, and a sub-period
stability check over consecutive ~5y windows (~3y for the short leg).

**Verdict: UNSTABLE → KILL.** No spectral peak on any series clears the
white-noise floor (min `wn_exceed_prob` = 0.37; the largest peak would
be exceeded by chance in ~37% of pure-noise realizations). Band shares
match flat-spectrum expectation within ~1pp everywhere. The single
recurring feature — a broad ~2–3-week hump — reappears across windows
but sits at noise level and is decaying in the most recent window;
monthly+ cycles show 0 reappearances on every series. Stage-2
(spectral-band power as regime feature) was gated on stability and was
not pursued; consistent with the prior wavelet screen
(`docs/reports/edge-exhaust/spectral-screen-2026-12-15.md`: 0/672
directional cells).

## Deliverables (commit c948255774a on dispatch branch)

- `docs/reports/spectral-stability-2026-12-19.md` — memo with verdict,
  period tables, stability tables, caveats, kill recommendation.
- `docs/reports/spectral-stability-2026-12-19.json` — machine-readable
  artifact (peaks, band shares, per-window stability detail).
- `experiments/trading-strategy-eval/spectral_periodogram.py` — the
  probe (re-runnable: `--data-dir experiments/gold-thb-usd-causality/data`).

## Prior failure

Attempt 1 died on a devin-lane concurrency-cap zombie claim — no work
was lost; this run did the full task.

## How to verify

```
python3 experiments/trading-strategy-eval/spectral_periodogram.py \
  --data-dir experiments/gold-thb-usd-causality/data \
  --out-json /tmp/out.json   # needs numpy/pandas (any lab venv)
```

Data note: the lab CSVs are gitignored living feeds maintained on
tony-dell's exec checkout; I pulled fresh copies via `ssh
tony-dell-m2m` for the analysis, then reverted the three tracked CSVs
(`xau_usd.csv`, `usd_thb.csv`, `xau_usd_ohlc.csv`) so the commit
carries no unrelated data churn. The JSON was regenerated against the
committed snapshots so the artifact reproduces in-worktree.

lessons:
- Dispatch worktrees on con01 have no python env with numpy/pandas — `python3 -m venv /tmp/x && pip install numpy pandas scipy` works fine and is faster than ssh-ing to tony-dell for compute.
- Several `experiments/gold-thb-usd-causality/data/*.csv` files are TRACKED in git (xau_usd, usd_thb, xau_usd_ohlc), not all gitignored — `git status` after scp'ing fresh copies shows them modified; revert before committing or the card picks up unrelated data churn.
- When ranking spectral peaks for a stability probe, raw top-5 gets eaten by 2-5td microstructure noise — always add a cycle-range filter (>=10td) and a white-noise exceedance check, or "stable periods" are just the largest noise spikes re-found each window.
- Adjacent top peaks within the match tolerance are ONE feature, not several — SET50's 11.1/11.8/12.6/13.2td "four stable cycles" are a single ~2-3wk hump; cluster before counting reappearances.
- `set50.csv` has calendar gaps (e.g. 2005-10-05→12 missing) that print as huge fake returns; flag gap>5d returns — a single 17.7% "return" is really ~5 sessions.
