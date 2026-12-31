# Dispatch outcome — trading-pairs-hedged-groups-explore (OPS-2713)

Date: 2027-01-01 · Worktree: `dispatch-wt-20270101-011247-phase-a-cheap-screens-on-set-p`
Branch: `dispatch/20270101-011247-phase-a-cheap-screens-on-set-p` (committed, not pushed)

Re-ran the full card after the prior dispatch's worktree was lost
dirty on idc02. All phases executed end-to-end on the
`set_pit_stocks_tr` panel (288 names, TR-adjusted, 1984→2026-12-29,
incl. delisted).

## What changed / was found

- **Phase A screens** (`pairs_screen.py`, ~15min): 41,328 pairs →
  12,688 corr-gated → 1,055 coint-pass → **148 strict** at registered
  gates (55 borrowable, 94 alive-2025); residual-momentum LS screen
  marginal (NW t=1.68, IC t=4.24). Report:
  `docs/reports/trading-strategy-eval/pairs-screen-2027-01-01.md`.
- **Sign bug found+fixed**: `kappa_t` was slope/se (negative for
  mean-reverting pairs) so `kappa_sig>1.96` selected DIVERGENT pairs
  → strict=0. Corrected to -slope/se; strict=148. Caught because the
  funnel printed 0 — the frozen-gates discipline working.
- **Phase B**: `set-pairs-zfade` + `set-resid-mom-ls` registered in
  `strategy-registry.json` BEFORE any score (commits 70b2702, ecc0935).
- **Phase C scored variants** (cost-v2 BOTH legs + 3.5%/yr borrow,
  PIT universe incl. delisted, purged WF + DSR):
  - `set-pairs-zfade`: canonical **-25.9%/Sharpe -0.37**; negative at
    flat-15bps too (-22.5%) → gross signal negative; WF OOS Sharpe
    -0.21, **DSR 0.011 → REJECTED** (registry status=rejected).
  - `set-resid-mom-ls`: **+72.2%/Sharpe 0.57/maxDD -16.8%**; positive
    at all cost levels; DSR 0.97@n3 but 0.14 vs registry cumulative
    ~1993 → **MARGINAL** (status stays candidate; forward OOS arbiter).
- **Phase D oracle**: hindsight-best roster pair/month, no costs →
  +1342% over 59 opportunistic months — headroom exists only with
  perfect selection; frozen roster can't capture it.
- **Phase E paper**: `set_resid_mom_ls_paper.py` forward-only monthly
  ledger (rules_hash, holdings, benchmarks) verified emitting rows
  per the sector-paper convention; pair-level paper NOT built
  (variant dead). Job install = follow-up card work.
- **TRL artifacts**: stage-1/4/5/6 JSONs under
  `docs/reports/trading-lifecycle/trading-pairs-hedged-groups-explore/`.
- **Trials counter**: 1983 → 1993 (+10 scored variants).
- **Stress replay** (frozen catalog): pairs-zfade net-negative 5/6
  episodes; resid-mom-ls flat through covid-2020/set-2020-covid via
  regime6m gate, +5.8% in set-2024-25-political.

## Honest framing (per spec)

The hedged book that only lowers beta = deleveraging, not alpha.
Confirmed empirically: pairs-zfade is market-neutral (crash maxDD
3-10% vs SET -28%) but earns nothing — beta dampening without alpha.
resid-mom-ls is a defensive diversifier (Sharpe 0.57, maxDD -16.8%,
flat in crashes via regime gate) — it reduces drawdown more than it
adds return; not standalone alpha. Sleeve integration depends on
OPS-2712 meta-policy layer.

## How to verify

```
# artifacts
git log --oneline dispatch/20270101-011247-phase-a-cheap-screens-on-set-p
docs/reports/trading-strategy-eval/pairs-screen-2027-01-01.md
docs/reports/trading-strategy-eval/pairs-eval-2027-01-01.md
docs/reports/trading-lifecycle/trading-pairs-hedged-groups-explore/
experiments/trading-strategy-eval/{pairs_screen,pairs_eval,pairs_wf,resid_mom_book,set_resid_mom_ls_paper}.py
experiments/trading-strategy-eval/strategy-registry.json (set-pairs-zfade=rejected, set-resid-mom-ls=candidate, trials=1993)
```

Reproduce commands in `pairs-eval-2027-01-01.md` §Reproduce.

## spec_coverage

- item: "PHASE A — cheap screens on set_pit_stocks TR panel: (a) pair discovery via correlation/cointegration + spread half-life (OU mean-reversion speed vs cost hurdle); (b) sector-neutral grouping via residual momentum after sector-beta strip; (c) reuse clustered_edge.py / causality_screen.py. Zero trials burned."
  status: done
  note: pairs_screen.py funnel 12688→1055→148 strict (+resid-mom screen); clustered_edge.daily_collapsed_edge reused for NW-t; zero scored trials before registry (registry-first honored); report pairs-screen-2027-01-01.md
- item: "PHASE B — freeze rules before scoring: pair-selection rule, z-score entry/exit bands, sizing, hedge ratio (OLS vs total-return). Register-first."
  status: done
  note: rules frozen in pairs_eval.py header + registry entries set-pairs-zfade/set-resid-mom-ls committed BEFORE first score; hedge=OLS log-TR beta (TR economically correct); z_in{1.5,2,2.5}/z_out0.5/z_stop3.5/hold63d/pair_frac0.10
- item: "PHASE C — scored variants under contract: PIT universe incl. delisted names; cost-v2 BOTH legs (short = SBL borrow fee + SSF); purged WF + DSR — keep family small."
  status: done
  note: pairs_eval.py PIT monthly roster + daily book (delist force-close>45d, borrowable-gated); cost-v2 per-side both legs + 3.5%/yr borrow on short notional; pairs_wf.py purged/embargoed WF (19 folds) + deflated_sharpe DSR; family=6 grid cells; both variants scored + sensitivities (flat15, costx2)
- item: "PHASE D — oracle bound: hindsight-best pair per window = headroom ceiling."
  status: done
  note: oracle_bound() hindsight-best roster pair/month no-costs -> +1342%/59mo ceiling; oracle_pairs.json + oracle_pairs_monthly.csv
- item: "PHASE E — paper: extend set_sector_ls_paper.py machinery to pair level."
  status: partial
  note: pair-level paper NOT built (set-pairs-zfade rejected at verdict — no forward evidence needed); resid-mom-ls paper ledger built+verified (set_resid_mom_ls_paper.py, sector-paper convention, rules_hash); monthly job install is follow-up card work (job cards need install evidence)
- item: "HONEST FRAMING — hedged book that only lowers beta = deleveraging not alpha; success = excess return per unit market-neutral drawdown vs vol-scaled B&H; stress replay 2020/2022 required; depends on OPS-2712."
  status: done
  note: framing applied verbatim in verdicts + report; stress_replay.py frozen catalog run on both NAV tapes (covid-2020-crash, bear-2022, china-deval-2015, set-2014-coup, set-2020-covid, set-2024-25-political); OPS-2712 dependency noted in stage-6-resid-mom-ls

## lessons

- kappa_t sign convention: ds~s_lag slope is NEGATIVE for mean-reverting spreads; t-stat of kappa = -slope/se. Writing `coef/se` directly inverts the gate and silently selects the opposite population — always sanity-check funnel counts (0 survivors is a bug smell, not a result).
- Register-then-score ordering caught nothing here but the frozen-gates + small-family discipline kept DSR honest; WF grid of 6 cells + canonical = the whole family.
- cost-v2 both-legs + borrow is brutal on high-turnover hedged books: pairs-zfade lost 25.8% of equity to costs+borrow over 20y on 146x turnover — screen-level hurdle proxies must include BOTH legs' trading cost AND borrow accrual.
- roster churn is a hidden cost: 42% of pair exits were roster-drop force-closes, not z-exits — monthly re-selection on noisy trailing windows destabilizes positions; consider hysteresis (rank buffer) in any revival.
- dispatch checkpoint commits are mandatory: prior run lost 7 files dirty on idc02; this run committed after every phase (6 commits).
