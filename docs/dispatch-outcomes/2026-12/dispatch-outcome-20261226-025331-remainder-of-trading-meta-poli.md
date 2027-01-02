# Dispatch outcome — remainder of trading-meta-policy-chess-layer (phases 1-3 + expansion)

Card: `trading-meta-policy-chess-layer-spec-gap` (parent `trading-meta-policy-chess-layer`, OPS-2712)
Branch: `dispatch/20261226-025331-remainder-of-trading-meta-poli` — commit `dc1cc16de66` (not pushed, per dispatch rules)
Date: 2026-12-26, host con01

## What was delivered

**Phase 1 — frozen regime map.** `experiments/trading-strategy-eval/regime_map.py` emits ONE monthly
label series (risk-on / risk-off / chop / crisis) from existing features only: SET month-end
momentum mom1/3/6/12 (regime6m convention), 63d annualized vol, 252d drawdown, DFA Hurst h126/h252.
Frozen decision tree: crisis on fast-crash legs or deep-DD+weak tape; risk-off on mom6<=0; risk-on
needs mom6>0 & mom12>0 & h252>=0.50 & vol63<0.35; else chop. Thresholds set from regime semantics +
feature-tail inspection, NOT tuned on outcomes. Artifacts:
`docs/reports/trading-strategy-eval/meta-policy/regime-map-v1-{monthly,daily}.csv`, `.json`, `.md`
(264 month-ends 2005-01→2026-12: chop=93, risk-off=93, risk-on=60, crisis=18). Registered in
`strategy-registry.json` as `meta-regime-map-v1` — the classifier is itself a bet.

**Phase 2 — five switching rules pre-registered** in `strategy-registry.json` (wave=meta-policy)
before scores were read: `meta-regime-gate-flat` (a), `meta-regime-gate-gold` (b),
`meta-dual-momentum` (c, equity-vs-gold-vs-cash trailing-12m), `meta-vol-target` (d, 12% ann target /
21d realized vol, cap 1.0 de-risk only), `meta-dd-breaker` (e, -15% trip / -5% re-entry, daily grid).
Trials counter 1954 → 1960 (+6 incl. classifier).

**Phase 3 — portfolio sim + oracle bound.** `experiments/trading-strategy-eval/meta_policy_sim.py`
combines the six Phase-0 sleeve tapes into one NAV per policy on the SET trading calendar (other
sleeves ffilled mark-only), monthly decision grid (breaker daily), costs = cost_model_v2 per-name net
delta on equity arms + 15bp/side flat on gold/MAI + 5bp sleeve-switch fee. Oracle = hindsight-best
arm per month (perfect-play ceiling, includes cash). Outputs: per-policy `policies/*.nav.csv` (each
carries a `regime` column), `meta-policy-sim-2026-12-26.{json,md}`, and
`meta-policy-oracle-stress-2026-12-26.{json,md}` via `stress_replay.py oracle-bound` — contract PASS,
0 violations, 16 expected warnings (flat bench_corr inside episodes).

In-sample results (2007-01-03 → 2026-12-23):

| policy | nav | CAGR% | Sharpe | maxDD% | switches | cost_bps |
|---|---|---|---|---|---|---|
| always-sector-mom12 (incumbent) | 7.38 | 10.53 | 0.772 | -33.7 | 1 | 5 |
| always-gold-thb-bh | 5.55 | 8.96 | 0.557 | -34.1 | 1 | 20 |
| ew3-sector-gold-cash | 3.91 | 7.06 | 0.898 | -13.2 | 1 | 10 |
| meta-dual-momentum | 8.54 | 11.34 | 0.689 | -39.5 | 24 | 209 |
| meta-vol-target | 4.66 | 8.02 | 0.792 | -30.0 | 140 | 417 |
| meta-regime-gate-gold | 2.21 | 4.05 | 0.362 | -27.9 | 148 | 2589 |
| meta-dd-breaker | 2.86 | 5.40 | 0.518 | -36.4 | 14 | 156 |
| meta-regime-gate-flat | 1.07 | 0.35 | 0.085 | -26.3 | 44 | 875 |
| oracle (ceiling, not a candidate) | 15502 | 62.12 | 3.08 | -11.4 | 144 | 449 |

**Honest read:** NO registered switching rule beats the always-sector-mom12 incumbent on Sharpe.
meta-dual-momentum leads rules on CAGR (+116pp vs incumbent) at worse Sharpe/maxDD; meta-vol-target
edges Sharpe (0.792 vs 0.772) but gives up ~270pp of return. The regime gate is too restrictive
(risk-on only ~25% of months) and monthly granularity + switch costs eat the oracle headroom —
oracle CAGR 62% vs best rule 11.3% is the quantified gap this phase exists to measure. Per-episode
stress read (oracle-bound artifact): gate-flat and dd-breaker sit flat (net 0) through every stress
window but miss the recoveries; dual-momentum +10.9% covid-2020-crash, +46.0% set-2024-25,
-6.2% china-deval-2015; regime_flips 0–7 per episode — no whipsaw.

**EXPANSION (partial):** survivor-correlation refreshed on the common monthly basis
(2015-08→2026-12, n=54): sector-mom12 vs LS 0.464, vs MAI ~0.19–0.21, vs gold ~-0.04 — modest,
switching headroom plausible; mai-dual-mom vs -sma200 corr 0.976 (near-duplicates). Stress puzzles
covered via the per-episode oracle-bound artifact. sector-mom12-ls already in the oracle arm set.
NOT done: CAND-1 breadth tilt (has own card `trading-cand1-breadth-tilt-card`), MAI proxy sleeve
(forward ledger lives on tony-dell), cadence layering (monthly grid only), further sleeves.

**Phase 4 — paper promotion: not triggered.** No causal rule beat the incumbent on risk-adjusted
in-sample metrics, so there is no winner to promote; forward-OOS calendar time remains the binding
constraint regardless (program-ledger-2026-12-18). If a later variant wins, the forward-ledger
mechanism is the set-sector-paper monthly job pattern.

Trail doc: `docs/ssot/jobs/trading/2026-12-26-meta-policy-phases1-3.yml`.
Cost panel: `data/cost-model-v2/cost_panel.pkl` rebuilt in-worktree (gitignored) — 290 syms,
liquid-cohort median 15bps/side.

## How to verify

- `python3 experiments/trading-strategy-eval/regime_map.py --help` then re-run to regenerate
  `regime-map-v1.*` (needs `--data` pointing at SET price data).
- `python3 experiments/trading-strategy-eval/meta_policy_sim.py --help`; full re-run produces the
  policies/*.nav.csv + sim JSON/MD. Requires pandas (venv used: pandas 3.1.2 / numpy 2.5.5) and the
  Phase-0 sleeve tapes under `docs/reports/trading-strategy-eval/sleeve-tapes/` plus
  `data/cost-model-v2/cost_panel.pkl`.
- `python3 experiments/trading-strategy-eval/stress_replay.py check-oracle-bound
  docs/reports/trading-strategy-eval/meta-policy/meta-policy-oracle-stress-2026-12-26.json` → ok:true.
- Registry entries: `jq '.strategies[] | select(.wave=="meta-policy") | .id'
  experiments/trading-strategy-eval/strategy-registry.json` → 6 ids; trials cumulative 1960.

## spec_coverage

- item: "PHASE 1 — freeze the regime map: ONE monthly regime label series (risk-on/risk-off/chop/crisis) from existing features; frozen rules registered like a strategy"
  status: done
  note: regime_map.py + regime-map-v1.{csv,json,md}; meta-regime-map-v1 registered in strategy-registry.json as a bet; thresholds frozen pre-scoring.
- item: "PHASE 2 — pre-register ~5 switching rules (regime gate→flat, regime gate→gold, dual momentum, vol-targeting, drawdown circuit-breaker)"
  status: done
  note: all 5 registered in strategy-registry.json before scores read; each scored once by meta_policy_sim.py; trials +6.
- item: "PHASE 3 — portfolio sim + oracle bound: combine sleeve tapes into one NAV with switching costs; hindsight-best regime assignment per month"
  status: done
  note: meta_policy_sim.py + policies/*.nav.csv + meta-policy-sim-2026-12-26.{json,md} + oracle-bound stress artifact (contract PASS).
- item: "PHASE 4 — paper promotion: winner gets forward ledger, same TRL gates"
  status: partial
  note: no winner — no causal rule beat always-sector-mom12 on Sharpe in-sample; promotion not triggered. Remainder = a winning variant + forward-OOS calendar time (program-ledger-2026-12-18).
- item: "EXPANSION — more sleeves (LS borrow-aware, CAND-1 breadth tilt, MAI proxy) added slowly"
  status: partial
  note: sector-mom12-ls already in oracle arm set; CAND-1 has own card trading-cand1-breadth-tilt-card; MAI proxy blocked on tony-dell forward ledger.
- item: "EXPANSION — cadence layering (quarterly vi + monthly sector + daily MAI)"
  status: not-done
  note: sim grid is monthly (dd-breaker daily); cadence layering needs per-sleeve decision calendars not yet built.
- item: "EXPANSION — stress puzzles (2020 crash, 2022 bear replay — regime classifier must not whipsaw)"
  status: done
  note: meta-policy-oracle-stress-2026-12-26.{json,md} covers all 6 catalog episodes; regime_flips 0-7 per episode, no whipsaw; gate-flat/breaker flat through every window.
- item: "EXPANSION — survivor-correlation check (a4_survivor-correlation.json gates whether switching adds value)"
  status: done
  note: monthly corr matrix recomputed on common window in meta-policy-sim report — correlations modest (max 0.464 vs incumbent), headroom plausible.

## lessons

- Worktree `experiments/<exp>/data` can hold git-TRACKED seed files even though `data/` is gitignored — replacing the dir with a tier symlink shows phantom `D` deletions; restore tracked files and symlink tier entries inside the real dir instead.
- System python on con01 lacks pandas — build a venv (`python3 -m venv`, pip install pandas numpy) before running experiment sims.
- The tier mirrors `data/` but NOT `data/cost-model-v2/` outputs — rebuild cost_panel.pkl in-worktree via cost_model_v2.py (it reads through the tier symlink fine).
- Monthly regime labels are sticky by construction — a "risk-on" gate that only fires ~25% of months destroys value vs a sleeve that already self-gates internally; check label frequency before registering gate rules.
- `stress_replay.py oracle-bound` needs a `regime` column on the policy tape for whipsaw counting — emit it even for regime-free rules (ffill the classifier's daily series).
