# Dispatch outcome — lab-breadth-divergence-retest (2026-12-19)

## What was done

Episode-level re-test of the two breadth-sweep B2 survivors, exactly
per the pre-registered `research/breadth_divergence_retest.yml`
(committed `168d5308820` BEFORE scoring; script
`experiments/fdi-sector-impact/research/breadth_divergence_retest.py`,
B=2000 seed=11). Data: `set_breadth_daily.csv` regenerated on idc02
via `live/derive_set_breadth.py` over the same 291 PIT panels
($DATA_DIR mirror) — validated by identical calendar (12,653d /
6,395 valid), signal-day counts (1,115 / 729) and contiguous-run
episode counts (110 / 77) vs the sweep.

## Result — both signals KILL

- **B2a divergence-top:** gap-21 episode onsets n=32 → **+0.19%/21d,
  wrong sign**, anchor p=0.64, circular-shift p=0.63. All variants
  (contiguous n=110 p=0.31/circ 0.47; thinned n=102 p=0.63/circ
  0.60) NULL.
- **B2b catch-up mirror:** gap-21 onsets n=37 → **−0.28%/21d, wrong
  sign**, p=0.34, circ 0.53. Contiguous (n=76, +0.53%, anchor
  p=0.017) and thinned (n=84, +0.58%, anchor p=0.0025) look good but
  **collapse under the clustering-preserving circular-shift placebo
  (0.25 / 0.18)** — confirmed autocorrelation artifact, the exact
  failure mode the sweep flagged.
- **T2 incremental value:** distance-from-high gate ~irrelevant —
  near52w-alone episodes +2.53%/21d (bullish, opposite hypothesis),
  flat-alone NULL; nb10 sign separates ~1.3–2.2pp in every dist52
  decile → motivated new hypothesis `set-breadth-momentum-nb10`.
- **T4 overlay:** gated out per pre-reg (B2a failed) — no
  promote-to-overlay-study. T4 correctly not run.

## Deliverables

- `docs/reports/breadth-divergence-retest-2026-12-19.md` — full
  scorecard, 2×2 cells, decile table, reproduce steps.
- `research/breadth_divergence_retest.yml` — pre-registration.
- `experiments/fdi-sector-impact/research/breadth_divergence_retest.py`
  — scoring script (commits `168d5308820` prereg, `bb810c19c60` rest).
- `docs/ssot/idea-register.yml` — `set-breadth-divergence-timing` →
  `verdict-dead` with findings; new `set-breadth-momentum-nb10`
  (stage=captured); `experiment_counts.breadth-divergence-retest`.
- New card **`lab-breadth-momentum-nb10` (OPS-2766, backlog)** — the
  honest survivor candidate from the T2 decomposition; spec requires
  the same episode+circular-shift gauntlet.

## How to verify

```bash
cd <worktree> && .venv/bin/python \
  experiments/fdi-sector-impact/research/breadth_divergence_retest.py
# -> experiments/fdi-sector-impact/data/breadth_divergence_retest_summary.json
```

Needs the two `set_pit_stocks*` symlinks into
`experiments/gold-thb-usd-causality/data/` (see report Reproduce) and
a pandas venv. T4 path untested end-to-end (gate failed before panel
load) — machinery is copied verbatim from breadth_sweep B5.

spec_coverage:
  - item: "1. EPISODE-LEVEL re-test (gap-21 episodes, matched placebo of episode starts, n/mean/p/era-split)"
    status: done
    note: "T1 gap-21 + contiguous sensitivity + circular-shift, B=2000 — report §T1"
  - item: "2. INCREMENTAL VALUE vs distance-from-52w-high decile"
    status: done
    note: "T2 2×2 cells + distance-alone controls + dist52-decile table — report §T2; conditional anchor pools degenerate (42/119 cand) flagged pool_tiny, cell means + controls carry the answer"
  - item: "3. NON-OVERLAPPING DAYS variant (every-21st signal day)"
    status: done
    note: "T3 thinning + post-hoc circular-shift — report §T3"
  - item: "4. divergence-top → bad months for 52w-high sim IF episode-level survives"
    status: done
    note: "Gate failed (B2a p=0.64 wrong-sign) → reported gated_out per pre-reg; overlay study correctly not run"
  - item: "Pre-register episode definition + tests BEFORE scoring"
    status: done
    note: "research/breadth_divergence_retest.yml commit 168d5308820 before scoring run; 2 labeled post-hoc circ-shift additions documented in report"
  - item: "Report ALL incl NULL; docs/reports/breadth-divergence-retest-<date>.md"
    status: done
    note: "docs/reports/breadth-divergence-retest-2026-12-19.md"
  - item: "taxonomy/idea-register updated; explicit PROMOTE/MONITOR/KILL per signal"
    status: done
    note: "idea-register verdict-dead + new captured entry + experiment_counts; verdicts KILL/KILL in report headline"

lessons:
  - "Circular-shift placebo is the decisive test for clustered daily-state signals: B2b anchor p=0.0025 -> circ-shift p=0.18; run it on EVERY sparsification variant, not just episode starts."
  - "Gap-21 episode clustering gives far fewer episodes than contiguous-run min_len=3 (32 vs 110) — regime onsets ≠ run starts; pre-register which 'episode' you mean."
  - "matched_anchor_test t-stat needs event_pos filtered to finite excv (edge episodes have NaN fwd windows) — fixed mid-run."
  - "Conditional placebo pools restricted to a complement cell can be tiny (42-119 cand) — flag pool_tiny; cell means + distance-alone controls answered T2 anyway."
  - "set_breadth_daily.csv is NOT in the data tier — regenerate via live/derive_set_breadth.py over $DATA_DIR set_pit_stocks symlink; output reproduces sweep counts exactly."
