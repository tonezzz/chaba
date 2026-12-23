# Dispatch outcome — idea-evaluation pipeline v1 (OPS-2448)

Card: `idea-evaluation-pipeline-v1-register-cro-2c52ff`
Branch: `dispatch/20261215-115809-tony-directive-2026-12-14-for-`
Commit: `b2944440f29` (+ this outcome doc)

## What was built

Tony directive 2026-12-14 — "cross every idea with recorded ideas,
evaluate/test systematically, batch work is efficient." All five v1
deliverables plus the approved scope addition:

1. **`docs/ssot/idea-register.yml`** — 10 seeded live ideas
   (sector-rotation→ledger, industry-linkage→screening/wave-3 doing,
   seasonal→parked revisit 2027-12, vi-us→ledger, etoro→parked-on-access,
   bovespa-overlay→ledger, dxy-gold→ledger, mid-cap→verdict-dead,
   verdict-calibration→ledger, news-sentiment→screening) with the full
   schema (stage/hypothesis/data_needs/cards/lessons/screens/findings/
   revisit_after/updated) and the workflow documented in the file
   header. `findings[]` entries carry `confirms`/`contradicts`/
   `invalidates` artifact links — seeded with the canonical OPS-2446 →
   SYNTEC/CK/QH verdict-trigger invalidation. `experiment_counts` gives
   per-family test totals (declared, approx-flagged) for FDR disclosure.
2. **`docs/ssot/templates/research-idea.yml`** — intake card template:
   falsifiable hypothesis + kill condition, crosscheck output, data
   audit, cheapest test, pre-registered verdict criteria, stage, and
   the findings-links obligation.
3. **`scripts/idea-crosscheck.py`** — `<idea text>` →
   `contradicts:`/`already-tested:`/`related:` buckets across the
   register, live board-api `/cards` (local-card fallback), MDDB
   `chaba-lessons` cross-search (CMS plane, graceful degrade), and
   `docs/reports/**` filename+heading matches. Verified live on three
   queries: sector-momentum → register:sector-rotation; oil-winter →
   CONTRADICTS finding:seasonal (prior REJECTED verdict); mid-cap →
   register:mid-cap verdict-dead + findings.
4. **`scripts/idea-status.py`** — stage × domain matrix, parked list
   with PAST DUE flags (`--check` exits 1 for sweep hooks), schema
   warnings (required fields, stage/source enums, parked-without-
   revisit_after), and experiment counts declared vs observed harness
   runs. Renders clean: no schema warnings on the seed.
5. **`experiments/gold-thb-usd-causality/screens/`** — batch harness v1:
   `hypotheses/*.yml` configs + `run_screen.py` + `plugins.py`
   (stdlib+PyYAML; runs anywhere). Plugins: `builtin.single_series`
   (month_in/dow_in/tom/close_gt_sma/mom_sign, all_of/any_of),
   `builtin.pair_corr` (lead-lag corr + sign hit-rate + spread), and
   `subprocess` wrappers for `signal_screen.py`,
   `regime_calendar_screen.py`, `factor_test.py` (exec-host only —
   report `unavailable` elsewhere, still recorded). Standard stats
   block per cell: `{n, hit_rate, mean_fwd_ret, t_stat, spread,
   net_spread, per_year_consistency, replicate, survive,
   multiple_testing_flag}` with a same-half-unconditional replicate
   gate. Every run (ok/unavailable/error) appends `runs/*.json`.

## Proof — seasonal migrated end-to-end

Register entry updated (finding logged), config
`hypotheses/seasonal-gold-year-end.yml` run on local XAU data:
Dec-Jan window is screen-grade POSITIVE — survive on all 3 horizons
(hit 62–74%, t 5.8–17.2, ~81% of years positive, replicates both
halves; overlapping-window t inflation caveated in the finding).
Supports keeping the parked 2027-12 deep re-test — does not replace
it. Second config `xau-usdthb-leadlag-lag1` proves `pair_corr` and
honest nulls (corr −0.007, t=−0.42).

## Verify

```bash
python3 scripts/idea-status.py            # stage x domain + parked + counts
python3 scripts/idea-status.py --check    # rc=1 iff parked past due
python3 scripts/idea-crosscheck.py "oil winter seasonality"
python3 experiments/gold-thb-usd-causality/screens/run_screen.py --list
python3 experiments/gold-thb-usd-causality/screens/run_screen.py \
    experiments/gold-thb-usd-causality/screens/hypotheses/seasonal-gold-year-end.yml
```

## Not in v1 (documented v2 path in screens/README.md)

Batch run-all mode, automatic per-family FDR correction, register
auto-update from surviving cells, dispatch-primer auto-crosscheck
wiring (procedure is documented in the register header + card
template; the scripts are the tools — wiring is the next card).

lessons:
- Dispatch worktrees on con01 lack the gitignored lab CSVs — builtin
  harness plugins must be stdlib-only to prove end-to-end here;
  pandas-dependent research scripts only run on exec hosts.
- Overlapping forward-return windows inflate t-stats badly (seasonal
  screen showed t=17 on a known-weak anomaly) — the replicate gate and
  FDR flag are load-bearing, not decoration.
- write tool can silently create files under a mistyped sibling
  worktree path — verify `ls` after write when the path is long.
