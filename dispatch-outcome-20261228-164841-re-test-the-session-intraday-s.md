# Dispatch outcome — set-session-intraday-jump-retest (attempt 2)

Card `set-session-intraday-jump-retest` (OPS-3536), dispatch
`20261228-164841-re-test-the-session-intraday-s` on con01,
executor=devin. Commit `efa40b53926` on
`dispatch/20261228-164841-re-test-the-session-intraday-s` (5 files,
+3677). Not pushed — dispatch close-out merges.

Attempt 1 was a routing failure, not a work failure: the opencode
ops-readonly lane produced a host-health fixture
(`evals/opencode-lane/out/set-session-intraday-jump-retest.json`) and
ignored the research spec; Tony re-routed to codemod/devin. This run
did the actual research.

## What was done

- Pulled `set_jump_risk_scores.csv` (41.5MB, 29 names, daily
  2003-05→2026-12-25) via ssh from tony-dell's LOCAL tier copy — it is
  absent from con01's `$DATA_DIR` tier AND from the canonical source
  the sync mirrors (ops gap, carded separately).
- New script `experiments/trading-strategy-eval/session_intraday_jump_conditioned.py`:
  builds per-symbol-day panels from `set_intraday` 5m/15m/1h bars for
  the 29 scored names, replays the registered session-intraday rules
  (1h via `day_row_1h` verbatim; 5m/15m via a label-based port verified
  identical to the registered orb15/gap15 definitions), joins the
  **lag-1** `score_h5` (PIT — score_t uses close-of-t data), and
  reports regime-split hit-rate/mean-net plus per-date paired
  hi-minus-lo differences.
- Robustness script `session_intraday_jump_robustness.py`: same-day
  (leaky) score, per-date cross-sectional decile, and `score_emp_h5`
  variants.
- Report `docs/reports/trading-strategy-eval/session-intraday-jump-conditioned-2026-12-28.{md,json}`
  + jobs trail `docs/ssot/jobs/experiments/2026-12-28-session-intraday-jump-retest.yml`.

## Result

**Hi-jump days do NOT degrade session-intraday signals.** On the
powered 1h panel (14,137 symbol-days, ~490d): every hi75/topdec-vs-
lo50/vlo paired day-diff has |t|<1.6. The lunch-gap fade family is
mildly *stronger* on hi-jump names (1h gap-fade gross +19.8bp hi75 vs
+12.2bp lo50; gapdn-long +23.6 vs +9.3; best net cell −5.4bp at 30bp
RT — still sub-cost). fh1/orb/close-trend are ~zero-edge in all
regimes. Same-day score join produces spurious positive momentum diffs
(orb1h +12.9bp t=3.71) — pure lookahead, documented. Verdict: jump
score remains a sizing/avoidance flag (per radar-jump-risk-overlay),
not a session-intraday gate. Shadow/advisory only; no registry change.

## Verification

- End-to-end run on con01, fresh `/tmp/jumpvenv` (pandas 3.1.2):
  5m=761 / 15m=1,332 / 1h=14,137 symbol-days, 29 symbols each.
- 15m rules checked line-equivalent to registered `day_row_15m`
  (same OR/scan/gap legs); 1h reuses eval1's function verbatim.
- Lag-1 join verified per-symbol on the score file's trading-day
  index; regime balance ~34% hi / 38% lo / 28% mid.
- Realized-move sanity: lagged topdec → |day ret| 135bp vs 114bp lo50
  (1h) — regime separation real but modest (score predicts 5d fwd
  extremes).

## Ops gap found (carded)

`ops-jump-risk-scores-tier-gap` (OPS-3554, backlog): the scores CSV
exists only in tony-dell's local `~/CascadeProjects/chaba-data/` tier
copy — absent from canonical
`~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`, so
`chaba-data-sync.sh` never propagates it; `daily_loop._jump_score_map`
silently returns {} on every non-dell host.

spec_coverage:
  - item: "Re-test session-intraday edge conditioned on set_jump_risk_scores.csv (29 names through 12-25)"
    status: done
    note: "score file ssh-pulled from tony-dell tier; 29 symbols x daily scores joined lag-1 to intraday panels"
  - item: "Question: on hi-jump days (score_h5>=0.75 or top decile) do intraday momentum signals degrade?"
    status: done
    note: "answered NO — report session-intraday-jump-conditioned-2026-12-28.md; all 1h paired diffs |t|<1.6, gap-fade family mildly improves"
  - item: "Data: set_intraday {sym}_bk_{5m,15m,1h}.csv + set_jump_risk_scores.csv + set_pit_stocks panel"
    status: done
    note: "5m/15m/1h bars used for all 29 names; set_pit_stocks underlies score construction (not re-joined — scores precomputed)"
  - item: "Method: replay session-intraday entry rules on 5m/15m bars; split outcomes by jump-score regime; report hit-rate/mean-net delta hi vs lo"
    status: done
    note: "5m+15m replayed per spec; 1h added for statistical power (~490d vs ~28-46d); hit-rate + mean-net deltas reported per regime + paired day-diff t"
  - item: "Output: docs/reports/ or evals report + comms summary on this card"
    status: done
    note: "report MD+JSON in docs/reports/trading-strategy-eval/; final comms posted to card"
  - item: "Shadow/advisory only — no live wiring"
    status: done
    note: "no registry/live changes; diagnostic only, noted in report + registry untouched"

lessons:
  - set_jump_risk_scores.csv is NOT in the shared data tier on satellite hosts — lives only in tony-dell's local tier copy; check canonical source before assuming $DATA_DIR has a file (carded ops-jump-risk-scores-tier-gap).
  - Jump-hazard score_h5 is a trailing percentile of an OOS probability computed through day-t close — always lag-1 join for same-day intraday conditioning or the regime leaks the outcome (same-day join showed fake +12.9bp t=3.71 orb1h 'edge').
  - Fine-bar session rules port cleanly by ICT hm labels: morning <13:00, afternoon >=14:30, OR=first 30min, fh1=<11:00 — identical economics across 5m/15m/1h.
  - con01 has no system pandas — python3 -m venv + pip install pandas numpy is sufficient for analysis scripts.
