# Edge-exhaustion program — backlog ledger — 2026-12-18

Parent card: `edge-exhaust-program` (BEN-2535, program
`trading-strategy-evaluation`). This is the living ledger for the
exhaustion backlog: every candidate edge × the five ordered gates, the
tooling status of each gate, and the open cards that carry the remaining
work. Supersedes the 2026-12-15 "known status" paragraph in the card spec
as the current-state reference; the spec's gate order still stands.

Machine-readable sources: `strategy-registry.json` (updated 2026-12-18,
`trials.cumulative_scored_variants = 1,119`), the per-study reports in
this directory, `docs/ssot/trading-lifecycle.yml` (TRL stage machine).

## 1. The five gates — tooling status

| # | gate | status | tooling / evidence |
|---|---|---|---|
| 1 | PIT-universe rescore (`set_constituents_pit.csv` gating) | **DONE as tooling; applied to all equity candidates** | `set_pit_stocks/` price panel + `set_constituents_pit.csv` (SET50/SET100 membership, 2005→); `set_sector_pit_audit.py`, `scripts/vi-th-pit-book.py` pit leg, `set_pit_factor_paper.py` (live mom6 job). Residuals: 12 delisted "dark cohort" names unscorable (Yahoo fundamentals gone — bound quantified in `pit-universe-delisted-2026-12-15.md`, ~1–3pp); sector classification is current-snapshot not PIT (bounded, direction-quantified); **no MAI PIT membership/turnover source exists** — irrelevant while MAI candidates are index-level only |
| 2 | total-return / corporate-action adjustment | **DONE** | `build_total_return.py`, `corporate-actions-v1.jsonl`, `detect_series_breaks.py` (cards `trading-corporate-action-total-return`, `edge-exhaust-total-return-prices`, both done 2026-12-15). TR variants of book sims committed (`vi-th-pit-book-tr*`, `tr_sensitivity.py`) |
| 3 | realistic cost + liquidity model | **DONE** | `cost_model_v2.py` per-name Amihud+vol panel calibrated to 15bps/side on the liquid cohort (`cost-model-v2-2026-12-15.md`); re-scored sector-mom12 (`sector-cost-v2-2026-12-15.json`, incl. 2× sensitivity) and vi-th-pit-book (`vi-th-pit-book-costv2-2026-12-15.json`). Index-level candidates (MAI, gold) use flat per-side costs — MAI survives 0.30%/side |
| 4 | purged/embargoed walk-forward + deflated-Sharpe vs registry trial count | **DSR DONE + encoded; purged WF is ad-hoc only** | `deflated_sharpe.py` + `multiple_testing_census.py`; registry `multiple_testing` rule live (register-before-score, trials counter, DSR≥0.95 promotion bar). Census N≈1,083 variants / ~2,286 runs; counter now 1,119. Purged WF exists only inside `mai_dual_mom_edge_exhaust.py` and `mom6_pit_stress.py` — **no shared harness** (gap G1 below) |
| 5 | paper tournament / promotion bars | **RUNNING — this is now the bottleneck** | Forward books accumulating untouched: MAI dual-mom OOS (`tag=oos`, started 2026-12-12), sector-mom12 live ledger, vi-paper book (holdout from 2026-12-13), gold OOS ledgers. Promotion bars = registry status transitions gated by TRL stage machine (`docs/ssot/trading-lifecycle.yml`) |

**DSR reality check (the number that governs everything):** at
N≈1,119 trials a daily-frequency candidate needs ≈**Sharpe 1.47**
insample to clear DSR≥0.95; monthly candidates over ~20y need ≈1.1–1.2.
The best observed in-sample Sharpes are 0.55–0.75 — **nothing clears,
and nothing can at any plausible N** (verified down to N=5 in
`multiple-testing-2026-12-15.md` §4). In-sample statistics alone can no
longer promote anything in this program; every surviving candidate's
path to LIVE runs through forward-OOS paper evidence. The program's
binding constraint is now **calendar time**, not compute.

## 2. Candidate scoreboard (registry 2026-12-18)

### incubate-paper — forward OOS is the arbiter

| candidate | gates 1–3 | gate 4 (DSR) | status / next |
|---|---|---|---|
| `mai-dual-momentum` | N/A universe (index); TR n/a; survives 0.30%/side | SR 0.626 → DSR 0.13 @N=1000 — fails | Canonical reproduces exactly (+75.1%/0.63/54RT vs BH −67.9%). Edge is crisis-alpha: 100% of profit in 2020-23; purged WF selects flat params for 2023→26. Executable-proxy eval done (`mai-proxy-2026-12-15`). **Next: forward OOS only** (~6–12mo). Variant card `edge-exhaust-mai-dual-mom-px-sma200-entr` (OPS-2567) parked in backlog — the gated variant is a *different* strategy needing its own registry entry + book |
| `sector-mom12` (+regime6m, +global overlay) | PIT BoP rescore survives (+362.7%/0.56 vs +358.3%/0.55 insample); cost-v2 survives (354.1%/0.56, 296.6%/0.52 @2×) | SR ~0.56 → DSR 0.21 @N=1000 — fails | Strongest equity candidate. Caveat: sector labels are current-snapshot (bounded residual, documented in registry `pit_sector_check`). **Next: forward OOS ledger + LS variant below** |
| `vi-quality-value` (TH book, v1abs selector) | PIT book: v1abs excess +10.4pp (current80→PIT bound); cost-v2 delta ≈0 (quarterly EW, low turnover) | not computable (18 quarterly obs); forward book is the test | pit:rank scorer leg shows +47pp excess but rank-scorer is the eval harness, not the live selector. 2025 cohort-decay study done. **Next: forward vi-paper accumulation** |

### candidate — still inside the gates

| candidate | position | next gate work |
|---|---|---|
| `sector-mom12-ls` (dollar-neutral sector LS + regime gate) | evaluated-insample; **short-leg feasibility RESOLVED 2026-12-18** (`docs/reports/set-short-leg-feasibility-2026-12-18.md`: 100% SET100-PIT eligibility post-2026-11-16; expression = domestic SBL borrow basket + SSF/ETF fill-ins — Tony decision on expression) | borrow-cost modeling (SBL fee + SSF costs into cost-v2), purged WF, DSR, gated-LS paper ledger — card `sector-ls-v2-cover-on-demotion-rule-real-0fca7f` (OPS-2621) covers the ledger variant; card `set-sector-ls-expression-feasibility-can-3dded1` (OPS-2618) appears satisfied by today's memo — flag for verified-close |
| `session-intraday` (H0) | eval1 + gap-fade revival (2026-12-18, +13 trials → counter 1,119) both **rejected at cost**; only CAND-1 breadth-conditioned pm tilt remains as a sub-signal | needs a dedicated card if CAND-1 is to advance; intraday data archive is ~480d 1h — thin for gate-4 standards |

### dead / reject / retire (registry, do not re-run without new evidence)

`stock-mom6` (dead, p-it-artifact — mom6-pit stress confirmed on 4 axes),
`stock-dualmom`, `stock-trend`, `mean-reversion` (dead);
`set-daily-gainer-ls`, `god-pit-liquidity-premium`,
`candlestick-pattern-reversals` (reject);
`neglect-liquidity`, `liquidity-gated-momentum` (retire).
VI-US rank-score edge was a small-universe artifact
(`vi-us-universe-bound-2026-12-15.md`) — closed.

### gold lab (not registry strategies; program-covered via OPS-2541/2572)

Regime map verdict (`gold-regime-map-2026-12-15.md`): **no timing alpha
vs buy-and-hold** — the <=-2 "edge" was instrument-level
mean-reversion beta (2015–18 episodes, none since 2019); the dominant
defect is adverse-selection on the sell side in persistent uptrends
(−5.7 THB/day excess in the >2 regime, which is 100% of the 42d OOS
window). Only OOS-positive overlay is the volume filter (+105.8
THB/day excess, ~87% flat). Follow-up card `gold-sell-side-mtf-cap-oos`
(OPS-2572, backlog, low) tracks the sell-side-cap variant.

## 3. Open backlog map (cards carrying remaining work)

| card | ref | gate/role |
|---|---|---|
| `edge-exhaust-mai-dual-mom-px-sma200-entr-afaf99` | OPS-2567 | variant registration — needs own registry entry + OOS book if pursued |
| `edge-exhaust-signal-geometry` (parent) + `signal-geom-{lyapunov,ordinal-grammar,tda-pilot}` | OPS-2573 | new-screen backlog (frequency/nonlinear features) |
| `edge-exhaust-mai-ordinal-basket` | OPS-2622 | MAI ordinal-grammar book test on PIT basket |
| `trading-surrogate-model` | OPS-2583 | screening surrogate to prioritize variants (dispatched 2026-12-18) |
| `trading-verdicts-weaviate` | — | semantic graveyard search (TRL stage-0 dependency) |
| `jev-promotion-gate-dryrun` | — | promotion-gate dry run |
| `gold-sell-side-mtf-cap-oos` | OPS-2572 | gold sell-side variant OOS tracking |
| `sector-ls-v2-cover-on-demotion-rule-real-0fca7f` | OPS-2621 | sector-LS gated paper ledger variant |
| `set-sector-ls-expression-feasibility-can-3dded1` | OPS-2618 | **likely done** — feasibility memo landed 2026-12-18 |
| `trading-lifecycle-program` (parent) + `trl-scoreboard-page` + `trl-sweep-job` | OPS-2597/2600/2599 | TRL governance layer — stage machine defined, scoreboard + weekly sweep still backlog |
| `set-trading-strategy` | OPS-2222 | umbrella SET strategy card |
| `trading-execution-realism-capacity` | — | ADV-participation capacity bound (cost-model-v2 noted non-binding at current book sizes) |

## 4. Gaps found by this ledger pass

- **G1 — shared purged/embargoed walk-forward harness.** Gate 4's WF
  half exists only as copy-pasted research code (MAI, mom6 studies).
  Every future candidate (sector-mom12-ls next) re-implements it.
  Card filed this dispatch: `edge-exhaust-shared-walkforward-harness`.
- **G2 — OPS-2618 stale in backlog.** The short-leg feasibility question
  it asks was answered by `set-short-leg-feasibility-2026-12-18.md`
  (registry `sector-mom12-ls.status_reason` already cites it). Needs a
  verified-close pass, not re-dispatch.
- **G3 — program bottleneck is time, not compute.** With DSR closed at
  N=1,119, no in-sample result can promote; the highest-value work is
  (a) keeping forward books clean, (b) advancing `sector-mom12-ls`
  through its remaining gates since it's the most-developed candidate,
  (c) TRL sweep/scoreboard so stalls surface automatically.
- **G4 — MAI stock-level candidates have no PIT source.** Only matters
  if a MAI equity candidate emerges; `edge-exhaust-mai-ordinal-basket`
  works around it via index-level ordinal features.

## 5. How to verify

- Registry: `experiments/trading-strategy-eval/strategy-registry.json`
  (`updated: 2026-12-18`, `multiple_testing.trials.cumulative_scored_variants: 1119`).
- Gate reports: `docs/reports/edge-exhaust/*-2026-12-15*.md|json` +
  `vi-th-pit-book-costv2-2026-12-15.*`, `sector-cost-v2-2026-12-15.json`.
- TRL stage machine: `docs/ssot/trading-lifecycle.yml`; exemplar stage
  artifacts under `docs/reports/trading-lifecycle/`.
- This ledger regenerates by re-reading the registry + the report
  headers above; no separate data pipeline.
