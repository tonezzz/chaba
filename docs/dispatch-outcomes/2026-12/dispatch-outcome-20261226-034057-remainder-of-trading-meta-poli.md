# dispatch-outcome — 20261226-034057 remainder-of-trading-meta-poli

Card: `trading-meta-policy-chess-layer-spec-gap-spec-gap` (OPS-3409, gen=2
remainder of `trading-meta-policy-chess-layer`). Delivered the three
spec items uncovered by dispatch 20261226-025331 (phases 1–3 already
merged — not redone).

## What changed

- `experiments/trading-strategy-eval/meta_policy_sim.py` — EXPANSION
  cadence layering: `ARM_CADENCE` (VI=QE/4q, sector+LS=ME/12m,
  MAI family+gold=D/252d), per-arm native-cadence trailing-12m
  signals ffilled to the daily calendar, new pre-registered rule
  `meta-cadence-dual-mom` (daily argmax across arms, cash when all
  signals <= 0); `mai-proxy-ew` added to `ALL_SLEEVES`/`FLAT_ARMS`/
  `ARM_CADENCE`; writes `arm-calendars.json`; verdict block now
  computes the beat-incumbent read dynamically (was stale hardcoded
  text).
- `experiments/trading-strategy-eval/mai_proxy_sleeve.py` (new) —
  builds `sleeve-tapes/mai-proxy-ew/` (nav.csv, positions.csv,
  scorecard.json): MAI-index dual-mom signals executed on the
  EW-199 proxy, 0.15%/side; research/mark-only caveat carried.
- `experiments/trading-strategy-eval/meta_policy_forward.py` (new) —
  PHASE-4 mark-only forward shadow runner: monthly shadow books for
  the six monthly-grid rules against the tony-dell set-sector-paper
  oos ledger + gold nav + frozen regime labels; idempotent state;
  documents the 3 deferred daily-grid rules.
- `experiments/trading-strategy-eval/strategy-registry.json` —
  `meta-cadence-dual-mom` registered as trial 1961 (pre-registered
  before scoring; research-arm caveat in signal_cadence).
- `docs/reports/trading-strategy-eval/sleeve-tapes/mai-proxy-ew/` +
  `manifest.json` entry; `meta-policy/arm-calendars.json`;
  regenerated `meta-policy-sim-2026-12-26.{json,md}`,
  `policies/meta-cadence-dual-mom.nav.csv`, `policies/oracle.nav.csv`
  (oracle arm set gained mai-proxy-ew).
- Trail doc `docs/ssot/jobs/trading/2026-12-26-meta-policy-phase4-expansion.yml`.
- Follow-up card filed: `trading-meta-policy-forward-shadow-install`
  (OPS-3430) — tony-dell ssot.jobs.yml + systemd install of the
  forward runner, plus daily-marks extension for the deferred rules.

## Result

Rescored sim (2007-01→2026-12, 4,863 days): **meta-cadence-dual-mom
is the first registered rule to beat the always-sector-mom12
incumbent on BOTH Sharpe and CAGR in-sample** — CAGR 14.95%/Sharpe
0.869 vs incumbent 10.53%/0.772 — but with maxDD −47.5% (vs −33.7%),
111 switches/~1031bps cost, and mai-proxy-ew (a research-only arm)
in ~9% of book-days. Still below the DSR bar at trial 1961; in-sample
cannot promote per program-ledger-2026-12-18 — it is selection
evidence for the forward shadow now being instrumented.

Oracle ceiling rose to nav 20,322 (CAGR 64.3%) with mai-proxy-ew in
the arm set. `meta_policy_forward.py` verified on a synthetic ledger
(correct books/marks, idempotent) and on the empty-ledger path
(graceful exit — first real marks accrue after the 2026-12-31 oos
decision).

## How to verify

```
# rescore (needs pandas; cost panel gitignored — rebuild via
# experiments/trading-strategy-eval/cost_model_v2.py if absent)
python experiments/trading-strategy-eval/meta_policy_sim.py
# -> docs/reports/trading-strategy-eval/meta-policy/meta-policy-sim-2026-12-26.{json,md}
#    meta-policy/arm-calendars.json, policies/meta-cadence-dual-mom.nav.csv

# forward runner (empty-ledger path until 2026-12-31 oos rows exist)
python experiments/trading-strategy-eval/meta_policy_forward.py \
  --set-eval-dir <dir> --out /tmp/fwd
```

spec_coverage:
  - item: "PHASE 4 — paper promotion: winner gets forward ledger, same TRL gates"
    status: partial
    note: "No single winner promoted (cadence-dual-mom now beats incumbent in-sample but DSR/trial bar + forward-OOS gate block promotion). Forward shadow runner meta_policy_forward.py built + smoke-tested for all 6 monthly-grid rules; install carded OPS-3430; first oos marks accrue after 2026-12-31 close — calendar time is the binding constraint."
  - item: "EXPANSION — more sleeves (LS borrow-aware, CAND-1 breadth tilt, MAI proxy) added slowly"
    status: done
    note: "MAI proxy: sleeve-tapes/mai-proxy-ew built (research-only, manifest caveat) + in oracle arm set. LS borrow-aware: sector-mom12-ls already a Phase-0 arm with borrow+roll costs. CAND-1: delegated to existing card trading-cand1-breadth-tilt-card (backlog) — intraday sub-signal, not a daily mark-only sleeve."
  - item: "EXPANSION — cadence layering (quarterly vi + monthly sector + daily MAI)"
    status: done
    note: "ARM_CADENCE per-arm native decision cadences + meta-cadence-dual-mom rule implemented, registered (trial 1961), scored; arm-calendars.json artifact; best in-sample rule on Sharpe+CAGR (see Result)."

lessons:
  - "meta_policy_sim.py verdict note was hardcoded stale text — compute winner-read fields from stats, not literals, or rerun reports lie."
  - "Adding a sleeve to ALL_SLEEVES silently changes the oracle ceiling AND every rule whose arm set is ALL_SLEEVES — check which policies iterate the full set before rescore."
  - "Ledger-alignment bugs hide in month-end rekeying: set_sector_paper stores eq AFTER the earned month under earn_month — pct_change must be rekeyed onto earn_month, not date."
  - "spec-gap remainder cards: check for dedicated follow-up cards (CAND-1 had one) before re-implementing delegated items — delegation note beats duplicate work."
