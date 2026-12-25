# Dispatch outcome — set-short-leg-feasibility (research/decision memo)

## What was done

Produced the decision memo `docs/reports/set-short-leg-feasibility-2026-12-18.md`
answering the four feasibility questions for the two parked candidates,
plus new quantitative evidence:

- New script `experiments/gold-thb-usd-causality/research/set_ls_short_coverage.py`
  maps the actual sector-mom12-ls short book (bottom-tercile fine sectors,
  mom12, regime-up months only) to single names and measures borrow coverage.
  Artifacts: `docs/reports/set-ls-short-coverage-2026-12-18.json` +
  `set-ls-short-coverage-monthly.csv`.
- Copied gitignored lab data (`set.csv`, `set_pit_sectors.csv`,
  `set_pit_stocks/` 57MB) from tony-dell exec checkout per KNOWN_PITFALLS.

## Findings

1. **SET eligibility is a non-issue.** Post-2026-11-16 rules: eligible =
   SET100 ∪ SSF underlyings ∪ ETF/DR/NVDR. Eval universe ⊂ SET100 →
   100% of short-leg notional eligible (verified PIT, 239 months).
2. **Borrow inventory is the constraint, ~70% coverage.** Bualuang SBL
   snapshot covers 69.8% mean / 72.5% median of short notional in the
   137 regime-up months (p10 39%; 22% of months <50%; zero months at 0).
   TFEX SSF 124-name list ~73% name-share; union of SBL+SSF+CFD ~78%.
   Basket is ~27 diversified names/month → same-sector substitution
   absorbs the residual (OPS-2618 recommendation stands).
3. **CFD route is thin.** Only ~47 XBKK single-stock CFDs found
   (Just2Trade/Lime MT5 Global tape, 1:2 leverage) = ~37% name-share;
   eToro excludes Thai residents; Thai SEC doesn't regulate CFDs —
   grey zone, unverifiable financing costs. Rejected as primary route.
4. **ETF pairs too coarse** (~7 sector ETFs vs 27 fine sectors;
   ~⅓ of spread) — substitution leg only.
5. **Borrow cost fits the model.** SBL ~3.5%/yr ≈ 29bp/month carry vs
   the eval's modeled 45bp/month short cost — inside the envelope.
   SSF is a cheaper domestic alternative where an underlying exists
   (margin 5–20%, no recall risk, quarterly roll).

## Recommendations (in memo; board request raised for Tony's one-word call)

- **sector-mom12-ls → SBL borrow basket + SSF/ETF fill-ins** (marked
  recommended on board request `sector-mom12-ls-short-leg-expression-*`).
  Needs two model upgrades before paper wiring: cover-on-SET100-
  demotion + borrow-refusal same-sector substitution.
- **set-daily-gainer-ls → drop** — confirms existing registry `reject`
  (OPS-2638): ~47% borrow coverage <50% bar; masked sim net Sharpe
  −0.10…+0.33; selection effect can't be routed around.

## Verify

- Memo: `docs/reports/set-short-leg-feasibility-2026-12-18.md`
- Re-run: `cd experiments/gold-thb-usd-causality && python3
  research/set_ls_short_coverage.py --from 2007-01-01 --out /tmp/x`
  (needs gitignored `data/` from tony-dell exec checkout).
- Committed on `dispatch/25691218-141839-research-dispatch-decision-mem`
  (75662bf2f72). Not pushed, per dispatch rails.

lessons:
- Dispatch worktrees need the gitignored `experiments/gold-thb-usd-causality/data/` files — scp `set.csv`, `set_pit_sectors.csv`, `set_pit_stocks/` from `tony-dell:~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`; works fine over tailscale.
- The Bualuang SBL token dump is committed at `research/set_sbl_bualuang_2026-12-04.txt` — reuse `set_daily_gainer_v2.load_sbl_symbols()` instead of re-parsing.
- `set_sector_rotation.build_group_returns` returns `(G, cnt, R)` where R is the per-month-end stock return frame — reuse it for any name-level mapping of sector books.
- Thai short-sale eligibility post-2026-11-16 = SET100 ∪ SSF underlyings ∪ ETF/DR/NVDR; SET50 ⊂ SET100 in the PIT file, so the whole eval universe is eligible by rule — broker borrow lists are the real gate.
- TFEX Single Stock Futures (124 underlyings, 1000 shares/contract) are themselves short-sale eligible and are a domestic short route that avoids SBL borrow recall — worth checking before assuming SBL is the only path.
