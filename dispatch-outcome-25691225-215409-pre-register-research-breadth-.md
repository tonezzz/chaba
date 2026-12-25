# Dispatch outcome — lab-breadth-momentum-nb10

**Result: NULL verdict (explicit).** Pre-registered
`research/breadth_momentum_nb10.yml` (commit `f4eb310115c`, before
scoring) and scored with the `breadth_divergence_retest.py`
machinery — gap-21 episodes + contiguous-run + thinned variants,
matched-spacing anchor + circular-shift placebos, B=2000, seed=23.

Headline: **NEG** (nb10<0 → negative fwd-21d) gap-21 episodes n=25
show **+1.33%/21d — wrong sign** (anchor p=0.89, circ-shift p=0.80)
→ KILL. **POS** (nb10>0 → positive) gap-21 episodes n=52 show
+0.13%/21d; anchor p=0.0005 collapses under circ-shift p=0.366 →
NULL/MONITOR. The daily-state means (NEG −0.67%, POS +0.85%) were
confirmed autocorrelation artifacts — NEG's sign literally flips at
regime onsets. Residual descriptive finding: continuous nb10 →
fwd-21d excess is weakly real (Spearman ρ=0.114, circ-shift p=0.015;
monotone terciles −0.77/−0.36/+1.01%) — a level/regime covariate,
not a tradable onset signal.

spec_coverage:
  - item: "Pre-register research/breadth_momentum_nb10.yml BEFORE scoring"
    status: done
    note: "research/breadth_momentum_nb10.yml committed f4eb310115c before the scoring run; script header + summary.json cite the commit"
  - item: "Reuse breadth_divergence_retest.py machinery (gap-21 episodes, matched-spacing placebo, circular-shift, thinning)"
    status: done
    note: "breadth_momentum_nb10.py imports episodes_gap/contiguous_run_spans/matched_anchor_test/circular_shift_p verbatim from breadth_divergence_retest + breadth_sweep loaders"
  - item: "Test 1: nb10 sign daily-state fwd-21d excess vs matched placebo"
    status: done
    note: "T1_daily per sign: sweep anchor placebo (degenerate pool, reported NaN) + daily-mask circular-shift p (NEG 0.218, POS 0.0095)"
  - item: "Test 2: episode-level gap-21 + contiguous + thinned variants with circular-shift p — the honest test"
    status: done
    note: "T2_episode per sign x 3 clusterings x (matched anchor + circ-shift); gap-21 is the pre-registered primary"
  - item: "Test 3: magnitude/era-split"
    status: done
    note: "T3: nb10 tercile table (monotone) + Spearman rho with era halves + circ-shift p; era e1/e2 in every episode variant"
  - item: "Test 4 (optional): nb10 as continuous z-score"
    status: done
    note: "T4 ran (5,906 defined days): z-score Spearman rho=0.097 circ p=0.0175, monotone terciles"
  - item: "Report ALL incl NULL"
    status: done
    note: "docs/reports/breadth-momentum-nb10-2026-12-25.md reports every variant incl. degenerate anchor pools and NULLs"
  - item: "Data: set_breadth_daily.csv + SET index (derive via live/derive_set_breadth.py if absent)"
    status: done
    note: "set_breadth_daily.csv present in $DATA_DIR tier (through 2026-12-21); symlinked + set_pit_stocks for SET index; no re-derivation needed"
  - item: "Done-when: docs/reports/breadth-momentum-nb10-<date>.md + idea-register update (stage=captured entry) + explicit verdict"
    status: done
    note: "report written; idea-register set-breadth-momentum-nb10 stage captured->verdict-dead with 2026-12-25 finding; explicit verdict NULL"

Changed files (commit 51a00a24fb2 on dispatch branch):
- `research/breadth_momentum_nb10.yml` — pre-registration (f4eb310115c)
- `experiments/fdi-sector-impact/research/breadth_momentum_nb10.py` — scorer
- `docs/reports/breadth-momentum-nb10-2026-12-25.md` — report
- `docs/ssot/idea-register.yml` — set-breadth-momentum-nb10 -> verdict-dead

Machine output (gitignored): `experiments/fdi-sector-impact/data/breadth_momentum_nb10_summary.json`.

Verify: `python3 experiments/fdi-sector-impact/research/breadth_momentum_nb10.py`
after symlinking `$DATA_DIR/gold-thb-usd-causality/data/{set_pit_stocks,set_breadth_daily.csv}`
into `experiments/gold-thb-usd-causality/data/` (~4 min, reproduces the
JSON; seeds fixed).

lessons:
- "nb10<0 regimes are LONG (25 gap-21 episodes over 3,577 days) so episode-span +-21td exclusion leaves only ~236 era-clustered placebo candidates — matched anchor p is degenerate; circular-shift is the only trustworthy null at this sample size."
- "Daily-state sign effects can FLIP at regime onsets: nb10<0 daily mean -0.67%/21d became +1.33% at gap-21 episode starts — check onset-level stats before believing any clustered daily signal."
- "A weak continuous relation (Spearman rho~0.1 surviving circ-shift) can coexist with a dead sign-state timing test — level covariate != tradable onset signal; report both honestly."
- "set_breadth_daily.csv IS now in the $DATA_DIR tier (refreshed 2026-12-24) — the old 'not in tier, regenerate' pitfall is stale; check the tier before re-deriving."
