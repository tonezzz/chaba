# Dispatch outcome — gold-jump-hazard-thb-leg (OPS-2340)

Date: 2026-12-14 · Host: con01 · Branch: `dispatch/20261214-093841-in-experiments-gold-thb-usd-ca`
Card: `gold-jump-hazard-thb-leg` — research-only; daily-job wiring is a separate later decision.

## What happened

This was attempt 3. Attempt 1 (con01, `dispatch-wt-20261213-173652`) did
the implementation + data staging but died on a provider rate-limit with
2 uncommitted files; attempt 2 (idc02) died in ~2 min on the same
rate-limit signature. This run **salvaged attempt 1's worktree
wholesale** (it still existed, ~15h past last touch):

- `research/jump_hazard.py` `--leg {usd,thb}` diff — verified the base
  file was byte-identical to this worktree's HEAD, copied the modified
  file over.
- Report draft `docs/reports/2026-12-13-gold-jump-hazard-thb-leg.md`
  (base rates already computed).
- All staged `data/` inputs (gitignored): `xau_usd_spliced.csv`,
  `usd_thb_x_full.csv` (Yahoo THB=X), `cot_gc.csv`, `gld_flows.csv`,
  `news_sentiment_{xau,thb}.csv`, `fred_*.csv`, `usd_ext_baseline/`
  (same-window USD-leg baseline dir), and 3 completed thb-leg ckpts.

Then: fresh venv (sklearn 1.10 / pandas 3.1.2 / numpy 2.5.5), ran the
full sweep — `--leg thb --label {up,dn,abs2}` (3 sets × 2 models ×
h∈{1,5}) plus the same-window USD baseline (`--leg usd --data
data/usd_ext_baseline`) for all 3 labels — 6 parallel processes,
~25 min wall (incl. ~6 min of FRED fetch timeouts → stale-cache
fallback for DTWEXBGS/STLFSI4, disclosed in report caveats).

## Result — does the credit precursor transfer to the THB leg?

**Yes, but it no longer dominates.** On the identical 5,083-day window
(2003-12→2026-12), h5 up-jump:

- USD-leg baseline `B_credit_fred|lr`: lift **3.32**, Brier 0.0935 vs
  0.1003 climatology ✓ (primary)
- THB-leg `B_credit_fred|lr`: lift 2.67, Brier 0.1114 vs 0.1152 ✓ —
  transfers, era-stable (2.06/1.86/3.07 across 07-08/09-15/16+)
- THB-leg `A_thb_local|lr`: lift **2.90**, Brier 0.1112 — **wins both
  `up` primary slots**; 4 of top-8 |coefs| are baht features
  (thb_rv5/rv_ratio/rv60/dd52)
- `AB_thb_combined` dilutes (Brier ✗) — same pattern as OPS-2300

Coverage gain is real: THB leg has 639 vs 543 h5 up-jump events (+18%),
246 THB-only vs 150 USD-only days. dn/abs2 labels show the same
local-over-credit pattern. Full tables + era split + event study +
current state (THB gauges hot: up h5 score 0.881, abs2 h5 0.972 on
2026-12-11) in the report.

## Deliverables (committed `c0807bfa959`)

- `experiments/gold-thb-usd-causality/research/jump_hazard.py` —
  `--leg {usd,thb}` (usd default = unchanged OPS-2309 behavior/filenames;
  thb = XAU/THB labels + baht features, `thb_`-namespaced outputs)
- `docs/reports/2026-12-13-gold-jump-hazard-thb-leg.md` — full report
- Wiki `Education:Predictive-Maintenance-For-Market-Tail-Risk` — THB-leg
  milestone section appended (lesson-a45b8a2cc105), per standing
  wiki-update duty
- Runtime artifacts (gitignored, in worktree `data/`):
  `jump_hazard_report_thb_{up,dn,abs2}.json`, `jump_hazard_thb_*.csv`,
  `usd_ext_baseline/jump_hazard_report_*.json` + preds ckpts — NOTE:
  these live only in this dispatch worktree's gitignored data/; if a
  later card wants the THB daily series it must re-run `--leg thb`
  (deterministic, ckpts make reruns incremental) on a checkout with the
  staged inputs, or re-stage from tony-dell `~/gold-jump-spliced/data/`.

## Verify

```bash
cd experiments/gold-thb-usd-causality
python3 -m py_compile research/jump_hazard.py
# reports (gitignored data/, present in this worktree):
python3 -c "import json; r=json.load(open('data/jump_hazard_report_thb_up.json')); print(r['primary_choice'], r['base_rates']['up_h5'])"
# expect {'h1': 'A_thb_local|h1|lr', 'h5': 'A_thb_local|h5|lr'} and up_h5 base 0.12584/639
```

## Notes for the operator

- Attempt-1 worktree `dispatch-wt-20261213-173652-...` still holds the
  same uncommitted files + staged data; sweep will reap it — nothing
  unique remains there (all salvaged here).
- FRED was flaky from con01 (fredgraph.csv stream resets on
  DTWEXBGS/STLFSI4); script fell back to cache correctly. If THB-leg
  runs become recurring, pre-seed or retry those two series.
- No commits to master, no push, no deploy — per dispatch rules.

lessons:
- Dispatch worktrees on con01 CAN read sibling paths (~/CascadeProjects, other dispatch-wt-* dirs) — salvaging a dead attempt's dirty worktree is fair game and saved ~35min of re-implementation; the dirty-worktree-guard comms literally point at it.
- `--leg`-style output namespacing (TAG suffix on preds/report/csv) keeps new label families from colliding with the accumulating daily series — reuse that pattern for future jump_hazard extensions.
- FRED fredgraph.csv can stream-reset from con01 while cache stays valid — the script's 7-day freshness check + stale-cache fallback absorbs it, but expect ~6min of retry latency per run when >2 series go stale; pre-seeding caches avoids it.
- pandas 3.x + sklearn 1.10: `LogisticRegression(C=)` throws FutureWarning noise into logs — harmless, filter with `grep -v` when reading run logs.
