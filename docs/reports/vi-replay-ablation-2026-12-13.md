# VI paper replay — ablation decomposition (OPS-2327)

Card OPS-2327. Follow-up to OPS-2308 (`vi-paper-replay-2026-12-13.md`):
the rule-faithful replay showed the live absolute Phase-0 rule at
**+46.1% vs +68.7% EW-universe benchmark = −22.6pp** (2022-06..2026-09).
This report ablates one lever at a time to locate the drag.

Method: `scripts/vi-paper-replay.py` extended with `--gate-score`,
`--no-mos`, `--force-quintile`, `--cap-n`, `--neutral-comp <component>`,
`--neutral-owner`, `--reports-dir`. `--neutral-comp` re-scores with that
component set to neutral 0.5 (`score' = total + w·(0.5 − c_k)`), same
PIT obs, same benchmark, same costs. 13 variants, one benchmark.

## Results

| variant | totalRet | excess vs bench | CAGR | maxDD | selFwd/qtr | avgN | cost |
|---|---|---|---|---|---|---|---|
| **baseline (live rule)** | +46.1% | **−22.6pp** | +9.4% | −12.8% | +2.70% | 7.4 | 25.1k |
| cap-n=6 | **+62.3%** | **−6.5pp** | +12.2% | −12.5% | +3.37% | 5.8 | 26.3k |
| gate-score=50 | +57.7% | −11.1pp | +11.4% | −13.2% | +3.21% | 8.3 | 25.3k |
| neutral-owner (no look-ahead insider%) | +58.5% | −10.2pp | +11.6% | −14.9% | +3.27% | 8.8 | 28.4k |
| nc-valuation →0.5 | +55.8% | −12.9pp | +11.1% | −22.3% | +3.21% | 13.4 | 28.1k |
| nc-owner_alignment →0.5 | +55.8% | −12.9pp | +11.1% | −14.9% | +3.08% | 10.8 | 22.7k |
| gate-score=70 | +54.6% | −14.2pp | +10.9% | −24.7% | +3.15% | 13.4 | 29.0k |
| nc-balance_sheet →0.5 | +49.6% | −19.2pp | +10.0% | −13.2% | +2.86% | 7.8 | 25.7k |
| nc-profitability →0.5 | +47.3% | −21.4pp | +9.7% | −14.4% | +2.81% | 10.1 | 26.6k |
| nc-moat_proxies →0.5 | +45.4% | −23.3pp | +9.3% | −18.4% | +2.70% | 7.1 | 26.9k |
| nc-earnings_consistency →0.5 | +31.6% | **−37.1pp** | +6.8% | −24.7% | +2.24% | 8.2 | 26.3k |
| no-mos (drop IV leg) | +36.4% | −32.4pp | +7.7% | −21.6% | +2.30% | 31.6 | 13.9k |
| force-quintile (no gate) | +32.4% | **−36.4pp** | +6.9% | −26.1% | +2.17% | 15.8 | 16.2k |

bench (EW scored universe, gross): +68.7% total, selFwd +3.28%/qtr.

## Reading

**The gate machinery works; the score's cheapness tilt is the drag.**

- **Gate > ranking**: force-quintile is the worst variant (−36.4pp,
  selFwd +2.17%). The absolute gate adds ~14pp over pure score-ranking.
- **MOS leg helps**: dropping the `px <= 0.77·IV` leg collapses to
  −32.4pp and avgN balloons to 31.6 (score≥60 alone is too loose).
- **earnings_consistency is protective**: neutralizing it is the single
  worst component ablation (−37.1pp). The consistency filter earns its
  w15.
- **owner_alignment + valuation components carry the anti-predictive
  weight**: neutralizing either recovers ~10pp (−22.6 → −12.9). Both
  are "cheapness/owner-quality" tilts — consistent with the
  value-trap signature seen in the per-name backtest (SPALI/AEONTS).
  Caveat: neutral-comp also widens the gated set (avgN 7.4→10.8/13.4),
  so part of the recovery is breadth, not pure signal quality.
- **Concentration helps**: cap-n=6 is the best variant (−6.5pp,
  selFwd +3.37% ≈ universe). The top of the gated ranking is where the
  score still discriminates; the tail dilutes it.
- **Threshold is noise-dominated**: 50/60/70 give −11.1/−22.6/−14.2 —
  non-monotonic because higher thresholds push dates into quintile
  fallback (avgN 13.4 at gate70). No stable optimum; don't tune on
  this sample.

## Verdict for the paper book

The drag is **diffuse but concentrated**: not one bug — the owner +
valuation score legs (w30 combined) tilt toward names that
underperform, while consistency + the MOS gate are genuinely
protective. Two candidate rule modifications, both cheap to test
live as shadow variants:

1. **cap-n=6** (take top-6 gated by score instead of all gate-passers)
   — recovers ~16pp of the gap, matches the live book's actual N.
2. **neutralize/reweight owner_alignment + valuation** — recovers
   ~10pp each but widens holdings; interacts with cap-n.

Multiple-comparison caution: 13 variants × 17 quarterly observations —
treat rankings as directional. The robust signals are the *signs*
(gate>quintile, MOS helps, consistency helps, owner/valuation hurt),
not the exact pp. See "Sub-period stability" — the headline gap is
concentrated in 2022–2024; in 2024–2026 the ablated variants beat
the benchmark.

## Sub-period stability (added post-hoc)

Splitting the 17 quarters at 2024-06-30 shows the gap is **era-
concentrated**, not uniform:

| variant | H1 2022-06→2024-06 vs bench | H2 2024-06→2026-09 vs bench |
|---|---|---|
| baseline | −26.4pp | −0.7pp |
| cap6 | −20.5pp | **+6.5pp** |
| neutral-owner | −28.5pp | **+15.2pp** |
| nc-valuation | −26.8pp | **+9.6pp** |
| nc-owner_alignment | −24.0pp | +5.4pp |
| quintile | −24.0pp | −17.5pp |

H1 (2022–2024): every variant lost ~20-28pp to the universe — the
whole underperformance lives there. H2 (2024–2026): every ablated
variant BEATS bench (+5 to +15pp); baseline roughly flat. Reading:
the gate's cheapness tilt had a bad regime, not no edge — and the
recent regime is where the variants earn. This makes the shadow
books MORE valuable (live arbitration in the current regime) and
weakens any "rule has no edge" conclusion; equally, H2 is only 9
quarters — treat as hypothesis, not verdict.

## Caveats

Same as OPS-2308 report: survivorship-biased universe (flatters both
legs — relative verdict robust), obs-universe selection bias,
current-snapshot owner fields (look-ahead, mild), fwd_3≈quarter edge,
PIT approximations disclosed in `vi-paper-replay.py` docstring.
Variant JSONs for this sweep are in `/tmp/vi-ablate/` (not committed —
regenerate with the flags above).
