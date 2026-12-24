# Dispatch outcome — signal-geom-lyapunov (OPS-2580)

## What changed

- `experiments/gold-thb-usd-causality/research/lyapunov_screen.py` — new
  ~150-line screen: delay embedding (m∈{3,5,8}, τ = MI first-min cap 5),
  Rosenstein largest-Lyapunov, Grassberger-Procaccia correlation dimension,
  rolling 500d windows step 63d, 19 phase-randomized surrogates per window.
- `docs/reports/edge-exhaust/lyapunov-2026-12-15.md` — report (verdict below).
- `docs/reports/edge-exhaust/lyapunov-2026-12-15.json` — 678 per-window rows.
- `docs/reports/edge-exhaust/lyapunov-2026-12-15-summary.json` — asset×m rollup.
- Commit `04cd7cb8b11` on `dispatch/25691215-234157-on-tony-dell-80-lines-delay-em`.
- Follow-up card filed via board-api: `lyapunov-follow-up-volatility-preserving-5245b1`
  (OPS-2629, backlog/low) — AAFT/GARCH surrogate null to close the
  volatility-clustering loophole.

## Result — NULL (the valuable kind)

Daily log returns of SET (97 windows), MAI (86), XAU-THB= xau_usd×usd_thb (43)
are consistent with stochastic + volatility clustering, not deterministic
chaos:

- λ_obs median 0.0085–0.0110/day vs surrogate median 0.0076–0.0100; excess
  ~0.001/day (~10–15%). Even at face value 1/λ ≈ 90–110 days — no
  short-horizon predictability.
- λ beats all 19 surrogates (p=0.05 floor) in only 12–50% of window×m cells;
  D2 is below surrogates in 80–98% — small, systematic, GARCH-signature
  deviations, not a low-dimensional strange attractor.
- No time-variation: λ/D2 flat early vs late windows for all assets.

Sanity-checked on synthetic data: logistic map r=3.9 → λ≈0.12–0.20 (cleanly
separated), AR(1)/white noise ≈ 0.01–0.04. Method discriminates chaos from
noise; these markets land on the noise side.

## How to verify

```
cd experiments/gold-thb-usd-causality/research
python3 lyapunov_screen.py   # ~4 min, writes the two JSONs, prints summary
```

Data is read from `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`
(gitignored lab data — lives in the exec checkout, not the worktree).
Report: `docs/reports/edge-exhaust/lyapunov-2026-12-15.md`.

## Notes

- Card's earlier 21:07 comms had an IN-SESSION RESULT with different
  magnitudes (λ≈0.058 set m3); that ad-hoc run left no script/report in the
  repo. This dispatch's verified implementation is the durable artifact.
- `--out ../../docs/...` is WRONG from `research/` (resolves to
  `experiments/docs/`); the script default `parents[3]` is correct — do not
  pass `--out`.

lessons:
- In `experiments/gold-thb-usd-causality/research/`, `../../docs` resolves to `experiments/docs`, not repo `docs/` — use the script's default --out (parents[3]) or `../../../docs`.
- Lab CSVs (set.csv, mai.csv, xau_usd.csv, usd_thb.csv) are gitignored and absent from dispatch worktrees; read them directly from `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/` on tony-dell — no copy needed.
- With only 19 surrogates the significance floor is p=0.05; report "fraction of windows at floor" rather than p<0.05 counts, and compare effect sizes (λ excess ~10%) not just significance.
- Phase-randomized surrogates preserve spectrum but destroy volatility clustering — GARCH-type dependence fakes a small positive-λ/low-D2 signature; name that confound explicitly in chaos-null reports.
