# Dispatch outcome — lyapunov-follow-up-volatility-preserving-5245b1 (gen-2)

## What was found

This is a **verify-only / no-op re-dispatch**. Generation-1
(`dispatch-outcome-20261226-043109-goal-implement-a-volatility-pr.md`) already
implemented the full surrogate-null study and its commit `a32bfb64e79`
("edge-exhaust: volatility-preserving surrogate null for Lyapunov screen
(OPS-2629)") is **merged to master** — verified via
`git branch --contains a32bfb64e79` (master + this dispatch branch).

Deliverables confirmed in-tree:

- `experiments/gold-thb-usd-causality/research/lyapunov_vol_surrogate.py`
  (AAFT + GARCH(1,1) residual bootstrap + EWMA + random-sign surrogates,
  seeded, `--jobs` parallel, `--selftest` mode).
- `docs/reports/edge-exhaust/lyapunov-vol-surrogate-2026-12-26.md` +
  per-window/summary/vol JSONs + `lyapunov-vol-surrogate-validation.json`.

## Verification this run

Rebuilt a worktree `.venv` (uv, python 3.12; numpy/pandas/scipy/arch — system
python 3.14 lacks pandas) and re-ran:

```
.venv/bin/python experiments/gold-thb-usd-causality/research/lyapunov_vol_surrogate.py \
    --selftest --out docs/reports/edge-exhaust
# selftest PASSED — 9/9 checks
```

`git status` clean afterward: the regenerated validation JSON is
byte-identical to the committed one — results fully reproducible.

Headline result stands (from the committed report): observed λ median sits
inside every surrogate band in all 9 asset×m cells — the phase-randomized
λ excess/D2 compression is explained by volatility clustering; residual
odd-order structure (leverage/vol-of-vol) is not deterministic chaos. Only
the random-sign (|r|-preserving) surrogate fully preserves real vol
clustering (LB-Q on r²: obs 64.1, signflip 64.0, garch 11.6, ewma 6.8,
aaft 3.0) — model-based nulls under-preserve and are therefore conservative.

## Repo-home gap (unchanged from gen-1)

The dedicated **trading-research** repository still does not exist. Verified
live on idc02 (`~/CascadeProjects/` contains only the unrelated
`trade`/`trade-repo` projects — github.com/tonezzz/trade, an ansible/docker
app, NOT quant research). Repo creation + dispatch registration is owned by
follow-up card **SYS-3441 `trading-research-repo-create`** (backlog,
spec'd). Standing up infra and pushing are outside dispatch rails, so the
migration seed remains `experiments/gold-thb-usd-causality/research/` +
`docs/reports/edge-exhaust/` on master until SYS-3441 lands.

## spec_coverage

```yaml
spec_coverage:
  - item: "Implement a volatility-preserving surrogate null (AAFT/GARCH) for edge-exhaust returns as a follow-up to Lyapunov research"
    status: done
    note: "lyapunov_vol_surrogate.py on master (a32bfb64e79); aaft+garch+ewma+signflip, 226-window rerun on SET/MAI/XAU-THB committed; selftest re-verified 9/9 this run."
  - item: "Hosted in the dedicated trading/research repository per owner instruction; Host/Repo idc02 / trading-research — verify exact host and repo availability"
    status: not-done
    note: "Repo verified absent on idc02 this run; creation owned by SYS-3441 (backlog). Cannot create infra/push under dispatch rails."
  - item: "Constraints: preserve statistical properties of volatility under surrogate generation while maintaining reproducibility"
    status: done
    note: "Seeded RNG; selftest checks determinism, marginal preservation, and per-surrogate vol-clustering fidelity (signflip exact)."
  - item: "Done-condition: tested surrogate generation script and validation report committed to the designated repository and pass numerical verification tests"
    status: partial
    note: "Script + validation report committed to chaba master and selftest passes 9/9 — but not yet in the designated trading-research repo (does not exist; SYS-3441)."
```

lessons:
  - "Gen-2 re-dispatch of an already-merged card: first check `git branch --contains <gen-1 commit>` and re-run the committed selftest — a verify-only pass with 'no-op:' comms is the correct close, not reimplementation."
  - "idc02 IS ssh-reachable from mn01 dispatch sessions (BatchMode works); ~/CascadeProjects/trade-repo is an unrelated github.com/tonezzz/trade app — don't confuse it with the missing trading-research repo."
  - "mn01 system python3 is 3.14 with no pandas — research selftests still need the worktree .venv (uv venv --python 3.12)."
