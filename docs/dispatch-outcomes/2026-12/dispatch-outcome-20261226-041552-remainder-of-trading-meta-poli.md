# dispatch-outcome — 20261226-041552 remainder-of-trading-meta-poli (gen-3)

Card: `trading-meta-policy-chess-layer-spec-gap-spec-gap-spec-gap` (OPS-3432,
gen=3 remainder of `trading-meta-policy-chess-layer`). Single uncovered item:
**PHASE 4 — paper promotion: winner gets forward ledger, same TRL gates**.
Branch `dispatch/20261226-041552-remainder-of-trading-meta-poli` @ `bd523261bc3`
(1 commit, not pushed — dispatcher merges).

## What changed

**TRL stage-6 VERDICTs applied to the meta-policy wave** — "same TRL gates"
made real on the committed in-sample evidence (`meta-policy-sim-2026-12-26`).
Six retrofit artifacts under
`docs/reports/trading-lifecycle/trading-meta-policy-chess-layer--<strategy>/stage-6.json`
(per-strategy dirs: the flat `<card-id>/stage-<n>.json` layout allows one
artifact per stage per card and all six rules share the parent card;
`card`/`strategy` fields carry the real ids). `trl_stage.py gate` verified,
then `registry-apply --write` consumed each:

- **dead/reject**: `meta-regime-gate-flat` (CAGR 0.35%/Sharpe 0.085),
  `meta-regime-gate-gold` (4.05%/0.362 — dominated by always-gold-thb-bh),
  `meta-dd-breaker` (5.40%/0.518 — flat through recoveries, same failure
  mode as the regime gate).
- **marginal → incubate-paper**: `meta-dual-momentum` (CAGR +0.81pp vs
  incumbent, Sharpe/DD worse), `meta-vol-target` (Sharpe +0.02 edge,
  CAGR −2.5pp — defensive overlay, deferred daily marks),
  `meta-cadence-dual-mom` (best in-sample Sharpe+CAGR, DSR-fail @N=1961,
  maxDD −47.5%, ~9% book-days in non-promotable mai-proxy-ew arm,
  deferred daily marks).
- `meta-regime-map-v1` left `candidate` — classifier component, not a book.

Registry diff kept minimal (re-applied with `ensure_ascii=True` to match
file convention — first pass rewrote the whole file with literal UTF-8).

**`experiments/trading-strategy-eval/meta_policy_promotion.py` (new)** — the
stage-7 PAPER evaluator: reads `meta-policy/forward/shadow-*.nav.csv`
(written by `meta_policy_forward.py`), computes `paper_oos_days` +
`paper_excess_vs_bench` (bench = `always-sector-mom12` shadow book — the
control arm on the same ledger/costs/calendar), emits/refreshes stage-7
artifacts, runs `trl_stage.py gate`, and on advance emits the
`trl_stage.py next` LIVE promotion payload to the forward dir — never
posts it (LIVE is Tony's human gate). Stage-7 `pass` requires ≥63 paper
days + positive excess + live marks; else `marginal` (blocked by design).
Stage-7 stubs emitted for the 3 marginal rules (0 days, marks pending).

**Trail doc**: `docs/ssot/jobs/trading/2026-12-26-meta-policy-phase4-trl-gates.yml`.

## Result

PHASE 4's promotion *path* is now fully wired end-to-end: forward ledger
runner (gen-2) → install card OPS-3430 (queued) → stage-6 verdicts applied
→ stage-7 artifacts live → evaluator emits the LIVE card payload when the
63-day gate passes. Literal promotion still cannot happen: no promotable
winner yet (cadence-dual-mom is marginal pending forward + a promotable-arm
variant — a NEW trial), 0 paper days accrued, first oos decision
2026-12-31 close, ~63-day floor ⇒ earliest gate-pass ~April 2027.
Calendar time + OPS-3430 install + Tony's LIVE gate remain — all tracked
outside this card.

## How to verify

```
# stage artifacts validate + gate (blocked correctly at 0 days)
python3 scripts/trading/trl_stage.py validate \
  docs/reports/trading-lifecycle/trading-meta-policy-chess-layer--meta-dual-momentum/stage-7.json
python3 scripts/trading/trl_stage.py gate <same>   # advance:false

# registry writeback landed
python3 -c "import json; [print(s['id'], s['status']) for s in json.load(open('experiments/trading-strategy-eval/strategy-registry.json'))['strategies'] if s.get('wave')=='meta-policy']"

# evaluator dry-run (needs pandas+pyyaml)
python3 experiments/trading-strategy-eval/meta_policy_promotion.py
# synthetic-verified: 108-day ledger -> verdict=pass, advance=True,
#   trl-meta-dual-momentum-s8-855f84 LIVE payload emitted
```

spec_coverage:
  - item: "PHASE 4 — paper promotion: winner gets forward ledger, same TRL gates"
    status: partial
    note: "Mechanism complete: forward shadow runner exists (meta_policy_forward.py, install carded OPS-3430), TRL gates now wired end-to-end — 6 stage-6 verdicts applied via registry-apply (3 dead/reject, 3 marginal→incubate-paper), stage-7 PAPER artifacts emitted, meta_policy_promotion.py emits LIVE payload on gate pass (synthetic-verified). Literal promotion impossible in-session: 0 paper days, first oos decision 2026-12-31, ≥63-day floor (~Apr 2027), cadence-dual-mom needs promotable-arm variant (new trial). Board request raised for closure decision."

lessons:
  - "trl_stage.py registry-apply --write dumps the registry with ensure_ascii=False — re-dump with ensure_ascii=True/indent=1 afterwards or the diff rewrites every non-ASCII char and merge-conflicts with concurrent registry writers."
  - "TRL artifacts are flat <card-id>/stage-<n>.json discovered non-recursively by trl_sweep/trl-scoreboard — multi-strategy cards need per-strategy dirs (trading-meta-policy-chess-layer--<strategy>) with real ids in card/strategy fields."
  - "Stage-7 gate needs verdict=pass + paper_oos_days>=63 + paper_excess_vs_bench present — a marginal verdict is the correct in-progress marker (advance=false by design)."
  - "Program convention (survivor_verdicts): weak-in-sample strategies stay incubate-paper with 'forward OOS is the arbiter'; dead is for ~zero-edge formulations — applied that bar to the 6 meta-policy rules."
