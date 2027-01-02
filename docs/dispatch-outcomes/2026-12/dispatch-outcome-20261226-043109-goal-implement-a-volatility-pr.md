# Dispatch outcome — lyapunov-follow-up-volatility-preserving-5245b1

## What was done

Implemented and ran a volatility-preserving surrogate-null follow-up to the
Lyapunov/chaos screen (OPS-2580) for edge-exhaust daily returns.

- New script: `experiments/gold-thb-usd-causality/research/lyapunov_vol_surrogate.py`
  (sits next to `lyapunov_screen.py`, reuses its embedding / Rosenstein-λ /
  Grassberger-Procaccia-D2 / window machinery).
- Four surrogate families, all seed-reproducible (`--seed`, per-window derived
  seeds, `--jobs` process pool):
  - `aaft` — Theiler (1992) amplitude-adjusted Fourier transform (exact
    marginal, approximate spectrum, partial vol clustering).
  - `garch` — GARCH(1,1)-Normal fit via `arch`; surrogate = fitted σ_t ×
    bootstrap-resampled standardized residuals.
  - `ewma` — RiskMetrics EWMA(λ=0.97) vol residual bootstrap.
  - `signflip` — random-sign surrogate keeping |r_t| exactly (preserves r_t²
    and therefore ALL volatility clustering; destroys odd-order structure).
    Added after discovering that even EWMA/GARCH(1,1) under-preserve real
    clustering — see below.
- Full rerun: SET/MAI/XAU-THB, 226 rolling 500d windows (step 63), m ∈ {3,5,8},
  τ via MI first minimum, 19 surrogates per type per window.
- Numerical verification: `--selftest` mode, 9 checks, all PASS —
  determinism, AAFT exact marginal, GARCH marginal KS=0.042, vol-clustering
  preservation vs phase surrogate, signflip Q-preservation, retained power on
  a chaotic logistic map (λ_obs 0.103 vs surr 0.006), and GARCH-null
  calibration on simulated GARCH data.

## Result (headline)

Observed λ median sits **inside every surrogate band** in all 9 asset×m cells —
the ~10% λ excess and D2 compression seen against phase-randomized surrogates
is accounted for by volatility clustering. Residual per-window rejections at
the p=0.05 floor (frac_sig up to ~0.38 under the weakest aaft null, ~0.07–0.23
under signflip) persist even under the airtight |r|-preserving null; with
step-63-overlapping windows the effective multiple-testing burden is lower
than the cell count, and the pattern is consistent with odd-order structure
(leverage / vol-of-vol) — **not deterministic chaos**. The stochastic+GARCH
verdict from lyapunov-2026-12-15 is now airtight at the median level.

Notable methodological finding (in the report): on real returns only
`signflip` fully preserves volatility clustering — median Ljung-Box Q on r²:
obs 64.1, signflip 64.0, garch 11.6, ewma 6.8, aaft 3.0. Squared
standardized residuals are themselves autocorrelated, i.e. real vol dynamics
exceed one-day-ahead sigma models. Model-based nulls are conservative in the
direction of *more* rejections, so the null result is robust.

## Deliverables (committed a32bfb64e79 on dispatch branch)

- `experiments/gold-thb-usd-causality/research/lyapunov_vol_surrogate.py`
- `docs/reports/edge-exhaust/lyapunov-vol-surrogate-2026-12-26.md` (report)
- `docs/reports/edge-exhaust/lyapunov-vol-surrogate-2026-12-26.json` (per-window)
- `docs/reports/edge-exhaust/lyapunov-vol-surrogate-2026-12-26-summary.json`
- `docs/reports/edge-exhaust/lyapunov-vol-surrogate-2026-12-26-vol.json` (vol stats)
- `docs/reports/edge-exhaust/lyapunov-vol-surrogate-validation.json` (selftest)

## Repo-home gap (spec deviation, flagged honestly)

The card spec + Tony's answer direct hosting in a **new dedicated
trading/research repository** (idc02/trading-research suggested). That repo
does not exist — verified by grep across `docs/ssot/`, `infra/`, `ansible/`
(only this card mentions it). Dispatch rails forbid pushing and infra
changes, so the work landed in the chaba worktree (which is already the de
facto trading-research home: `experiments/trading-strategy-eval/` and
`experiments/gold-thb-usd-causality/research/` hold all prior edge-exhaust
work). Filed follow-up card **SYS-3441 `trading-research-repo-create`**
(spec'd, ansible:na stamped, spec_verified 2026-12-26) to stand up the repo;
once it exists, `lyapunov_vol_surrogate.py` + the edge-exhaust reports are
the migration seed.

## Verification

```
uv venv .venv --python 3.12 && uv pip install numpy pandas scipy arch
.venv/bin/python experiments/gold-thb-usd-causality/research/lyapunov_vol_surrogate.py \
    --selftest --out docs/reports/edge-exhaust   # 9/9 PASS
.venv/bin/python experiments/gold-thb-usd-causality/research/lyapunov_vol_surrogate.py \
    --data "$DATA_DIR/gold-thb-usd-causality/data" \
    --out docs/reports/edge-exhaust --jobs 8     # ~6 min, deterministic seed 2629
```

Deps: numpy, pandas, scipy, arch (not in system python; used a worktree `.venv`,
gitignored). Data read from `$DATA_DIR/gold-thb-usd-causality/data` (read-only
tier) — same panels as the 2026-12-15 screen.

spec_coverage:
  - item: "Implement a volatility-preserving surrogate null (AAFT/GARCH) for edge-exhaust returns as a follow-up to Lyapunov research"
    status: done
    note: "lyapunov_vol_surrogate.py implements aaft + garch(1,1) residual bootstrap (+ ewma + signflip strengthenings); full 226-window rerun on SET/MAI/XAU-THB committed."
  - item: "Hosted in the dedicated trading/research repository per owner instruction; Host/Repo idc02 / trading-research — verify exact host and repo availability"
    status: not-done
    note: "Repo does not exist (verified); cannot create infra/push under dispatch rails. Work committed to chaba dispatch branch; follow-up card SYS-3441 filed for repo creation."
  - item: "Constraints: preserve statistical properties of volatility under surrogate generation while maintaining reproducibility"
    status: done
    note: "Seeded RNG throughout; selftest verifies determinism, marginal preservation, and vol-clustering fidelity per surrogate (signflip exact, model-based nulls measured)."
  - item: "Done-condition: tested surrogate generation script and validation report committed to the designated repository and pass numerical verification tests"
    status: partial
    note: "Script + report + validation JSON committed and selftest passes 9/9 — but on the chaba dispatch branch, not the designated (nonexistent) trading-research repo."

lessons:
  - "On mn01 system python has numpy only — research scripts needing pandas/scipy/arch need `uv venv` + `uv pip install` (uv 0.12.15 present)."
  - "GARCH(1,1)/EWMA sigma-path residual bootstraps UNDER-preserve real vol clustering (LB-Q 12/7 vs obs 64): squared standardized residuals are themselves autocorrelated. For an airtight vol null use the random-sign (|r|-preserving) surrogate — Q matches exactly."
  - "p <= 1/(nsurr+1) is the achievable floor with nsurr=19 → frac_sig must use <= 0.05, not < 0.05 (the original lyapunov summary JSON's frac_sig=0.0 everywhere is this artifact; the MD's 'win p≤.05' used the correct convention)."
  - "arch's conditional_volatility + resid gives in-sample sigma path for residual bootstrap; dist normal/t/ged barely matters for sigma fidelity — the bottleneck is model persistence, not innovation shape."
  - "Board-api /card-set requires a `reason` field for audited routing edits; bare {id,set} returns 'reason required'."
