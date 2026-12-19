# Dispatch outcome — trading-donchian-overlay-book-extensions

> **Re-land addendum (2026-12-20, attempt 2 on tony-dell):** this
> branch conflicted on `strategy-registry.json` at merge-sweep
> (phase-2 had claimed ordinals 1160–1194). Attempt 2 cherry-picked
> this commit, renumbered ordinals to **1195–1204**, re-ran the
> scorer, and bumped `trials.cumulative_scored_variants` to **1204**.
> X1/X3 results bit-identical; X2 shifted on a refreshed
> `set_pit_stocks` panel (control −9.0% vs −1.3% below; gated −17.6%
> vs −16.0%) — all 10 verdicts unchanged (reject). See
> `dispatch-outcome-25691220-022607-variants-register-in-strategy-.md`
> and the re-land note in `donchian-overlay-ext-2026-12-19.md`.

Card: `trading-donchian-overlay-book-extensions` · Date: 2026-12-19 ·
Research-only; no commits/pushes/deploys.

## What was done

Registered `donchian-overlay-ext` in `strategy-registry.json` BEFORE
first score (10 cells declared, X2 gate index declared = idx-set100),
then scored all three variant families with the program's honesty
stack (PIT, per-book costs, split-half 2021-01-01, NW-t lag 5, DSR vs
trials ordinals, window cap 2026-12-18):

- **X1 sector-mom12-ls** — added an `extra_gate` cfg hook to
  `set_sector_ls_v2.simulate` (ANDed with regime_gate; v2 behavior
  unchanged when unset) and re-ran the real engine: base reproduces
  canonical v2_realborrow EXACTLY (+205.26% / Sharpe_mo 0.53 /
  maxDD −28.32% / 239 months). Donchian veto keeps 66–72% of return;
  maxDD +5.7pp (n120) or −3.7pp worse (n55). Reject ×2. Notable:
  base book's edge is entirely pre-2021 (h2 −20.2%); n120 gate halves
  that bleed (h2 −4.9%) — closest miss, still below the frozen bar.
- **X2 vi-quality-value pit:v1abs** — declared idx-set100 gate (book
  NAV rejected: 18 quarterly obs can't warm n120). Flat-skip at each
  quarterly entry via `vi-th-pit-book.simulate`-identical accounting
  on verbatim artifact selections. Degenerate: n120/n55 gate states
  IDENTICAL at all 18 decision dates (verified); 13/18 quarters flat;
  gated −16.0% vs base −1.3%. Reject ×2 (both counted per
  counter_rule).
- **X3 gold** — both directions per spec. gate-long-only on
  `xau_thb_bg`: +47%/+66% vs B&H +213.7% (in-market only 30–37%).
  gate-as-overlay via `paper_trade.run(ext_flat=…)` on base +
  sm2-t15-mh730: THB truth is brutal — base +28.9k THB → −1.0k (n120)
  / +7.9k (n55, 22 RTs = churn); sm2 +40.3k → +2.8k/+16.0k. NW-t
  −2.2…−2.9 (significantly worse). Reject ×6.

**Verdicts: 0 candidate / 0 incubate-forward / 10 reject.** The
idx-set100 Donchian gate's edge does not generalize beyond the
long-only sector-mom12 expression it was found on — consistent with
the mtf regime-map finding that gold edge concentrates counter-trend.
No gate survives → no combined-book next experiment (spec: combos not
built here).

## Deliverables

- `docs/reports/trading-strategy-eval/donchian-overlay-ext-2026-12-19.{md,json}`
- `docs/reports/trading-strategy-eval/donchian-overlay-ext-2026-12-19/ledger_*.csv` (10)
- `experiments/trading-strategy-eval/donchian_overlay_ext_eval.py` (new scorer)
- `experiments/gold-thb-usd-causality/research/set_sector_ls_v2.py` (`extra_gate` hook)
- `experiments/trading-strategy-eval/strategy-registry.json` — entry
  status `reject` + scored note; `trials.cumulative_scored_variants`
  1159 → **1169** (ordinals 1160–1169)

## Verify

```
/tmp/eval-venv/bin/python experiments/trading-strategy-eval/donchian_overlay_ext_eval.py \
  --data /home/tony/CascadeProjects/chaba-data/gold-thb-usd-causality/data \
  --out docs/reports/trading-strategy-eval
```

(pandas/numpy venv; data = shared read-only tier. `--skip-x1/--skip-x2/--skip-x3`
for partial reruns.) Base reproductions are asserted in the JSON
`sanity_base_reproduction` block.

spec_coverage:
  - item: "X1 sector-mom12-ls: same idx-set100 Donchian gate on the LS variant book (v2 ledger) — help or hurt the dollar-neutral expression?"
    status: done
    note: "2 cells scored via real engine re-sim; both reject (keep 66-72%, DD +5.7pp/-3.7pp); report §2-3"
  - item: "X2 VI-TH quality-value book: gate at each quarterly rebalance (idx-set100 OR book NAV — pick ONE, declare it), flat-skip vs always-invested; honest few-obs reporting"
    status: done
    note: "idx-set100 declared in registry before scoring; 2 cells, both reject; n120/n55 degeneracy + quarterly-obs caveat reported"
  - item: "X3 gold book: Donchian gate on xau_thb or GC=F — flat when close < n120-low20 exit; compare vs existing MTF overlay + vol-gated variants; test BOTH directions"
    status: done
    note: "xau_thb_bg declared; 6 cells (long-only n120/n55 + overlay on base & sm2-t15-mh730); all reject; THB wealth + regime-map cross-ref in report"
  - item: "CONTRACT: PIT, realistic costs per asset class, split-half, NW-t, DSR vs trials, window caps per book's scored window"
    status: done
    note: "per-book native costs (LS engine real / VI COST_RT 0.004 / gold 0.12% RT); split 2021-01-01; NW-t lag5; DSR at ordinals 1160-1169; cap 2026-12-18"
  - item: "DELIVERABLE: donchian-overlay-ext-<date>.{md,json} + registry updates + verdicts; combined-book next-experiment note only if a gate survives"
    status: done
    note: "md+json+10 ledgers written; registry status=reject, trials 1159→1169; no survivors → no combo noted (per spec)"
  - item: "Done-when: all 3 variants scored, trials reconciled, verdicts recorded. Research-only."
    status: done
    note: "10/10 cells scored, ordinals 1160-1169 reconciled in registry + JSON trials block"

lessons:
  - "Quarterly-frequency gates can be degenerate: idx-set100 Donchian n120 vs n55 produced IDENTICAL states at all 18 VI quarter-end entries — check gate-state agreement at decision dates before assuming two distinct trials."
  - "A trend flat-gate on a counter-trend book is anti-signal, not neutral: gold ext_flat overlay turned +28.9k THB into -1.0k THB and INCREASED round-trips (16→22) via force-exit/re-enter churn — verify trade-count deltas, not just returns."
  - "worktree python3 lacks pandas; /tmp/eval-venv (pandas 3.1.2) was created earlier this session and works for all experiment scorers."
  - "vi-th-pit-book selections artifact only needs TR bars for the ~40 historically-picked names — worktree data/vi-backtest/bars already covered all of them after the earlier fetch; no need to rsync the full 13M cache."
