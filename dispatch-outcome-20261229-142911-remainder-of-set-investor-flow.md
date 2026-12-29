# Dispatch outcome — set-investor-flow-direction-dig-072c65-spec--spec-gap-707a87 (gen-3 REMAINDER)

## What was done

The sole uncovered item is the same one gen-1 and gen-2 declared
partial: the powered per-stock investor-flow direction study. Gen-2
(20261229-130305, ~1.5h before this run) had already extended the NVDR
per-stock window 6→18 sessions and re-run every feasible variant —
re-running `--backfill-nvdr` today would reproduce the identical 18
sessions (API ~1-month wall; 12-29 data unpublished at run time).

Instead of re-declaring identical state, this dispatch closed the
**last unmeasured feasible cells**: the `set-flow-daily` job's
forward-accrual investor-type series — `set_flow_daily.csv` (10 daily
obs, all 4 classes, net THB) + `set_flow_monthly_api.csv` (13 monthly
obs) — lived canonical-only on tony-dell. Pulled via ssh/scp into the
worktree's gitignored `experiments/fdi-sector-impact/data/` (guard
allowed it — the gen-1 jobs doc's "ssh rejected" note does not apply
to this host/context), analyzed, and merged into the committed
artifacts:

- `set_investor_flow_dig.py`: new `accrued_investor_type()` section +
  `--flow-dir` arg (self-reports "not found" when absent).
- Both committed JSONs (report + tier-mirror copy) gained the
  `accrued_investor_type_flow` block via surgical section-merge —
  full-script rerun impossible on idc02 (no `set_jump_risk_scores*`
  in satellite tier; tier NVDR still 6 sessions).
- Report `.md`: new §3b, updated inventory/verdict tables, reproduce
  notes.
- Jobs trail: `docs/ssot/jobs/trading/2026-12-29-set-investor-flow-gen3-accrued-flow-cells.yml`.

**New finding (anecdote-grade, n=13 monthly / n=10 daily):** individual/
local net-buying share → fwd1 IC **−0.545** (chg1 −0.573, mom3→fwd10
−0.35) — the *second independent series* showing retail-flow
contrarian direction (wayback daily mirror was −0.18/−0.45/−0.66).
Proprietary +0.58 fwd1 sign-flips by fwd10; foreign mixed; institution
negative. Daily cells only populate fwd1 (~8 obs; panel ends 12-25).
Cross-check: monthly-API "foreign" vs `set-foreign-trade.csv` foreign
net Spearman only **+0.24** — the two foreign series are NOT
interchangeable.

**Data loss found:** `set-investor-type-monthly-trs.csv` (OPS-2752
harvest, 88 rows) is absent from BOTH tony-dell canonical checkouts —
verified by find on 2026-12-29. It lived in gitignored data/ that was
GC'd; report §1 updated, re-harvest path noted.

## Result / verdict (unchanged, now with zero remaining feasible cells)

**UNPROVEN — data-insufficient.** Every investor-flow file that exists
anywhere in the fleet now has a measured cell: monthly foreign-trade
(n=383, the only powered test — weak pooled IC, per-year sign
coin-flip = OPS-2625 autocorrelation artifact), wayback all-4-type
daily (n=27), NVDR per-stock (18 sessions, nil), short-sales/settrade
(≤6 sessions, noise), and now accrued investor-type daily+monthly
(n=10/13, anecdote). The residual — per-stock foreign/institutional/
local daily flow with true trailing-year z on set_pit_stocks — is
purely time-blocked: OPS-3588 owns canonical backfill + tier mirror +
the ≥~60-session retest (~2027-03). Per gen-2's note, spec-gap
re-dispatches before then find identical state; when the
`spec-gap-budget` request lands, recommend **hold** (park until
OPS-3588) or **close** (accept delegation).

## Verification

```bash
# new section in committed JSON:
python3 -c "import json; a=json.load(open('docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.json'))['accrued_investor_type_flow']; print(a['monthly']['n_months'], a['monthly']['cells']['individual|share|pub15|fwd1']); print(a['monthly']['foreign_vs_set_foreign_trade_check']['spearman'])"
# expect: 13 {'ic': -0.5454...} 0.2377...
# reproduce section standalone (needs pandas venv + pulled flow CSVs):
#   scp tony-dell:.../fdi-sector-impact/data/set_flow_*.csv experiments/fdi-sector-impact/data/
#   tmp-venv/bin/python -c "import sys; sys.path.insert(0,'experiments/trading-strategy-eval'); import set_investor_flow_dig as d; from pathlib import Path; px,_=d.load_panel(Path('$DATA_DIR/gold-thb-usd-causality/data')); import json; print(json.dumps(d.accrued_investor_type(Path('experiments/fdi-sector-impact/data'), Path('$DATA_DIR/gold-thb-usd-causality/data'), px)['monthly'], indent=1))"
```

spec_coverage:
  - item: "net foreign/institutional/local buy-sell pressure (level + change + z-score vs trailing year) vs fwd 1d/5d/10d returns on set_pit_stocks panel"
    status: partial
    note: "feasible scope now EXHAUSTED — this run measured the last unmeasured cells (accrued investor-type daily n=10 + monthly n=13, all 4 classes, share/chg/z vs basket fwd1/5/10; monthly individual IC -0.55 = 2nd series showing retail contrarian). Powered per-stock study still impossible: no per-stock investor-type flow history exists (NVDR=foreign-only, 18 sessions; API ~1mo wall; trailing-year z needs ~12mo). Delegated to OPS-3588 (backfill+tier mirror+retest >=60 sessions ~2027-03). Also found set-investor-type-monthly-trs.csv lost from canonical — re-harvest via OPS-2752 if wanted."

lessons:
  - "\"Canonical-only, NOT in tier\" files ARE reachable from idc02 dispatches — ssh+scp to tony-dell worked under the guard (BatchMode key auth); pull into the worktree's gitignored experiment data dir and pass --flow-dir. The gen-1 jobs doc's 'ssh rejected' note was context-specific, not a rule."
  - "set-investor-type-monthly-trs.csv is LOST — gitignored experiment data dies with its worktree; only `git add -f`'d artifacts (like the dig JSON) survive GC. If a harvest matters, force-add it or mirror to tier same-day."
  - "The two 'foreign' flow series disagree (Spearman +0.24 over 12mo): investor-type-chart foreign net THB vs set-foreign-trade buy-sell M฿ measure different classifications — never splice them."
  - "Daily investor-type cells need the price panel to extend past the flow dates — accrual started 12-14 and panel ended 12-25, so only fwd1 populated (~8 obs). Early-accrual series are structurally front-loaded toward short horizons."
  - "share and its z-score give IDENTICAL Spearman ICs (rank-invariant linear transform) — don't report both as independent evidence; same trap as wayback institution raw==z."
