# Dispatch outcome — edge-exhaust-program (parent card / exhaustion backlog ledger)

## What was done

Processed kanban card `edge-exhaust-program` (BEN-2535) as the parent card
for the exhaustion backlog. The card's spec is a standing program spec, so
the deliverable is the consolidated backlog ledger: every candidate edge
mapped against the five ordered gates, with tooling status and the open
cards carrying remaining work.

**Deliverable:** `docs/reports/edge-exhaust/program-ledger-2026-12-18.md`
(commit `0f06db5907d` on `dispatch/25691218-152036-parent-card-for-the-exhaustion`).

## Findings (verified against registry updated 2026-12-18 + committed reports)

- **Gate status:** (1) PIT-universe rescore — tooling done, applied to all
  equity candidates (residuals: 12-name delisted dark cohort bounded,
  sector labels current-snapshot, no MAI PIT source); (2) total-return/
  corporate-action — done (`build_total_return.py`, TR book-sim variants);
  (3) cost+liquidity — done (`cost_model_v2.py` per-name panel, sector +
  vi-th re-scored, survives at 1× and 2×); (4) purged/embargoed WF +
  deflated-Sharpe — DSR done and encoded in `strategy-registry.json`
  (register-before-score, trials counter at 1,119, DSR≥0.95 bar);
  purged WF exists only as ad-hoc research code; (5) paper tournament —
  forward books running and now the bottleneck.
- **DSR reality:** at N≈1,119 nothing insample can promote (needs ≈Sharpe
  1.47 daily / ~1.1–1.2 monthly); verified insensitive down to N=5. Every
  survivor's path to LIVE is forward-OOS evidence — calendar time, not
  compute, is now the constraint.
- **Alive set:** `mai-dual-momentum`, `sector-mom12`, `vi-quality-value`
  (incubate-paper, forward arbiters); `sector-mom12-ls` most-developed
  candidate (short-leg feasibility resolved 2026-12-18 — SBL basket +
  SSF/ETF fill-ins); `session-intraday` candidate with only CAND-1 pm-tilt
  sub-signal left. Dead/reject/retire list unchanged; VI-US rank edge was
  a small-universe artifact.
- **Gold:** no timing alpha vs buy-and-hold (regime map); only OOS-
  positive overlay is the volume filter; sell-side-cap variant tracked by
  OPS-2572.

## Board actions

- Progress + final comms posted to `edge-exhaust-program`.
- **Filed** `edge-exhaust-gate-4-tooling-shared-purge-ca0dc8` (OPS-0108,
  backlog) — shared purged/embargoed walk-forward harness; gate-4 WF half
  was copy-paste per study and TRL stage-5 artifacts need a canonical
  `walk_forward` metric.
- Commented on `set-sector-ls-expression-feasibility-can-3dded1`
  (OPS-2618): feasibility memo `docs/reports/set-short-leg-feasibility-2026-12-18.md`
  already landed and the registry cites it — suggested verified-close
  instead of re-dispatch.

## How to verify

- Ledger: `docs/reports/edge-exhaust/program-ledger-2026-12-18.md`.
- Registry: `experiments/trading-strategy-eval/strategy-registry.json`
  (`updated: 2026-12-18`, trials=1,119).
- Card comms on `edge-exhaust-program` via
  `GET https://idc03.taila0626a.ts.net:10000/card/edge-exhaust-program`.

lessons:
- Parent/program cards whose spec is a standing directive produce best as a dated ledger artifact (candidate × gate scoreboard) committed to docs/reports/, not as card-field edits — the board stays live via comms pointers.
- board-api `/card` POST creates backlog cards fine from a dispatch session ({title,column,priority,program,tags,brief,spec,ref}); it returns the assigned ref (OPS-0108).
- The edge-exhaust DSR census (N≈1,119, bar ≈1.47 Sharpe) means in-sample promotion is statistically closed — check the registry `multiple_testing` block before proposing any new in-sample "winner" verification work.
- When auditing card staleness, check whether today's dated reports already satisfy the card's question (OPS-2618 was answered by a same-day memo the registry already cites) — comment suggesting verified-close beats re-dispatch.
