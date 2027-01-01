# Dispatch outcome — 25691226-050104-remainder-of-trading-meta-poli

Card: `trading-meta-policy-chess-layer-spec-gap-spe-spec-gap-0852ff` (OPS-3443)
Spec-gap chain: gen=4 root=trading-meta-policy-chess-layer — uncovered item: **PHASE 4 — paper promotion: winner gets forward ledger, same TRL gates**
Trail doc: `docs/ssot/jobs/trading/2026-12-26-meta-policy-daily-marks.yml`

## What I found

The PHASE-4 promotion *mechanism* was already fully wired by the merged
gen-3 dispatch (`meta_policy_forward.py` monthly shadow runner +
`meta_policy_promotion.py` TRL stage-7 evaluator that emits LIVE
payloads on gate pass — never posts them; LIVE is Tony's human gate).
What was genuinely missing — and what OPS-3430's second scope item
named — was **daily forward marks**, without which the three
daily-grid rules (meta-vol-target, meta-dd-breaker,
meta-cadence-dual-mom) could never accumulate paper-OOS evidence.

## What changed

- **`experiments/trading-strategy-eval/meta_policy_daily_marks.py`** (new)
  — daily mark-only NAV producer for all 6 tradeable sleeve arms.
  Equity arms reuse the `sleeve_tapes.py` builders verbatim (same PIT
  universe, `set_pit_stocks_tr` TR prices, cost_model_v2 per-name
  costs) so forward marks are literally the Phase-0 tapes extended by
  new data; MAI arms re-run the registered `score_wave1.run_mai`
  engine on live `mai.csv`; vi re-marks the newest committed
  `vi-th-pit-book-tr` artifact; gold is the XAU-splice × USDTHB
  buy-and-hold mark. `mai-proxy-ew` cannot be marked forward (proxy
  csv is a scratch artifact absent on the job host) — recorded as
  unavailable; cadence-dual-mom shadows on 6/7 arms.
- **`experiments/trading-strategy-eval/meta_policy_forward_daily.py`**
  (new) — daily shadow runner for the 3 deferred rules, same
  `shadow-<rule>.nav.csv` schema + flat 15bp/side + 5bp sleeve-switch
  convention as the monthly runner, writing into the same forward dir
  so `meta_policy_promotion.py` consumes them unchanged. Mirrors
  `meta_policy_sim.py` semantics, with two forward-correctness
  details: **confirmed month-ends** (a date is a month-end iff the
  next trading day is in a different month; the vol-target decision
  is processed on the first trading day of the new month but computed
  as-of month-end close, so the new book earns that day's return —
  identical nav path to in-sample; the in-sample sim's groupby-max
  partial-month artifact is deliberately not replicated) and a
  **decision-replay seed** (first run reconstructs each rule's current
  book/state from full marks history, emits one seed row at the
  latest mark, nav = 1 − entry cost; `--backfill` is verification-only).
- `meta_policy_forward.py` / `meta_policy_promotion.py` — deferred-rule
  docs/reasons updated to point at the daily pipeline; promotion
  stage-7 artifacts re-emitted (`--write`): meta-vol-target and
  meta-cadence-dual-mom flipped `marks_status` deferred→**live**;
  meta-dd-breaker remains terminal (registry dead).
- Seed forward books committed under
  `docs/reports/trading-strategy-eval/meta-policy/forward/`
  (`shadow-meta-{vol-target,dd-breaker,cadence-dual-mom}.nav.csv`,
  `state-daily.json`, `summary-daily.json`) — first mark 2026-12-24.
  `forward/marks/` gitignored (regenerable intermediates).

## Verification

- Marks == committed Phase-0 sleeve tapes on all common dates
  (max rel diff ≤ 7e-6) with fresh tails through 2026-12-24.
- `--backfill` vs in-sample `policies/*.nav.csv` (4,863 days):
  dd-breaker book agreement 100% / ret corr 1.0000; vol-target 97.1%
  (all diffs = one-row month-end confirmation shift, nav corr 0.9996);
  cadence-dual-mom 90.9% — every diff day is exactly a
  `mai-proxy-ew` hold (unavailable arm), zero other disagreements.
- Seed reconstruction matches in-sample tails; incremental run
  accrues correctly (idempotent re-run = no new rows).
- `meta_policy_promotion.py` dry-run: the two live incubate-paper
  rules report `marks=live`, `paper_oos_days=0`, verdict=marginal,
  advance=false — correct (calendar time binds, ≥63 days ≈ Apr 2027).

## Still pending (not this card's scope)

OPS-3430 (`trading-meta-policy-forward-shadow-install`, backlog) owns
the ssot.jobs.yml + systemd install on tony-dell for both runners —
daily marks+shadow after the ~08:45 data refresh, monthly shadow
after set-sector-paper. Until installed the committed seed books sit
at 2026-12-24. LIVE promotion itself remains Tony's human gate.

## spec_coverage

- item: "PHASE 4 — paper promotion: winner gets forward ledger, same TRL gates"
  status: done
  note: "All 9 registered rules now have forward shadow books under the same TRL gates (6 monthly via meta_policy_forward.py + 3 daily via meta_policy_forward_daily.py); promotion evaluator consumes both, stage-7 artifacts live. Remaining binding constraints — OPS-3430 install + ≥63 forward-OOS days — are calendar/install scope on a separate carded item, not spec work."

lessons:
- "Daily-grid shadow rules can't reuse a monthly ledger — but they CAN reuse the Phase-0 sleeve tapes: rebuild per-arm daily marks with the same sleeve_tapes builders and the forward evidence stays on the identical basis the TRL verdicts were scored on."
- "A 'month-end' is only knowable once the next month's first trading day exists — decide on the confirmation day with as-of-month-end signals and accrue the new book that same day; nav path stays identical to decide-at-close semantics while staying lookahead-free."
- "Spec-gap remainder cards can be fully covered by cards the parent dispatch already filed — always check for dedicated follow-up cards before attempting the work; here the real gap was OPS-3430 scope 2 (daily marks), not the promotion mechanism itself."
- "First-run state reconstruction beats backfill for forward books: replay decision logic (not nav) over marks history to recover open positions/hysteresis, then seed one row — keeps forward evidence honest while starting books 'now'."
