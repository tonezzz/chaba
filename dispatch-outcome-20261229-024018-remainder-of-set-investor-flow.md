# Dispatch outcome — set-investor-flow-direction-dig-072c65-spec-gap (REMAINDER)

## What was done

Covered the two spec items the parent dispatch
(`dispatch-outcome-25691229-020307-dig-do-set-investor-flow-featu.md`,
merged 0956c6eb) declared partial. Re-verified on idc02 tier first:
nothing has accrued since (NVDR stock daily still 6 sessions
2026-12-18→12-25; `set-investor-type-monthly-trs.csv`,
`set_flow_daily.csv`, `set_flow_monthly_api.csv` still canonical-only —
OPS-3588 owns backfill + tier-mirror paths + the ≥60-session retest
trigger).

1. **Closed the last untested investor class.** The wayback daily
   panel (n=27 days, the only multi-type daily series) had only
   foreign/institution cells — "local" was never measured. Extended
   `set_investor_flow_dig.py::wayback_daily` to all four types and
   regenerated the JSON (wayback block only — `set_jump_risk_scores*`
   are not in the satellite tier, so the full script can't rerun on
   idc02; other sections byte-identical to the tony-dell run).
   New cells: `individual_net_b` (domestic/local) ICs **−0.18 / −0.45
   / −0.66** at fwd1/5/10d — exact mirror of foreign (+0.20/+0.48/+0.71);
   `proprietary_net_b_z` noise (+0.18/−0.07/−0.13); institution raw ==
   its z (rank-invariant). Report §3 updated. Still n=27 anecdote —
   but every class the spec names now has a measured cell.

2. **Landed the JSON on the shared-tier path.** "JSON in shared tier"
   was declared impossible because $DATA_DIR is a read-only `--delete`
   rsync mirror. Found the durable path: the gold-lab canonical dir
   (`tony-dell:~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`)
   already contains git-tracked study outputs despite the root `data/`
   ignore. Force-added
   `experiments/gold-thb-usd-causality/data/set-investor-flow-2026-12-28.json`
   (same file as the report JSON) — after merge it is a tracked file,
   the exec checkout pulls it, and the nightly chaba-data-sync gold-lab
   leg mirrors it to `$DATA_DIR/gold-thb-usd-causality/data/` on every
   host (~≤24h). Runbook trail:
   `docs/ssot/jobs/trading/2026-12-29-set-investor-flow-spec-gap-remainder.yml`.

## Result / verdict (unchanged, now fully evidenced)

Direction-signal candidate: **UNPROVEN — data-insufficient.** Every
feasible variant of the specced study has now been run: monthly foreign
flow (n=383, weak pooled IC = known autocorrelation artifact), wayback
all-4-type daily (n=27, anecdote), NVDR per-stock (6 sessions, nil),
short-sales + settrade flow (≤6 sessions, noise). The powered per-stock
study requires flow history that does not exist yet — OPS-3588
(`set-flow-backfill-and-tier-sync`, backlog, spec_verified) owns the
backfill + mirror + documented retest at ≥~60 NVDR sessions (~2027-03).
A comment cross-referencing this outcome was posted on OPS-3588.

## Verification

```bash
# wayback cells in the committed JSON:
python3 -c "import json; c=json.load(open('docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.json'))['wayback_daily_investor_type']['cells']; print({k:v['ic'] for k,v in c.items() if 'fwd10' in k})"
# tier landing (after merge + next chaba-data-sync, ~<=24h):
ls "$DATA_DIR/gold-thb-usd-causality/data/set-investor-flow-2026-12-28.json"
```

spec_coverage:
  - item: "net foreign/institutional/local buy-sell pressure (level + change + z-score vs trailing year) vs fwd 1d/5d/10d returns on set_pit_stocks panel"
    status: partial
    note: "feasible scope exhausted: monthly foreign level/change/z12/z24 vs basket fwd1/5/10 (parent) + NVDR per-stock level/change 6d window + jump conditioning (parent) + this remainder added the missing local/proprietary wayback cells (individual_net_b -0.18/-0.45/-0.66 fwd1/5/10, n=27 anecdote). Powered per-stock daily flow + trailing-year z remain impossible — no such history exists; delegated to OPS-3588 (backfill + tier mirror + retest >=60 NVDR sessions ~2027-03)"
  - item: "Deliverable: docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.md + JSON in shared tier"
    status: done
    note: ".md+.json updated in docs/reports/trading-strategy-eval/ (committed); JSON also committed at experiments/gold-thb-usd-causality/data/set-investor-flow-2026-12-28.json (git add -f past data/ ignore, precedented tracked study outputs) -> lands in shared tier via chaba-data-sync gold-lab rsync after merge (~<=24h); in-repo copy is the live artifact now"
  - item: "Advisory only"
    status: done
    note: "no trading action; research dig only"

lessons:
  - "set_jump_risk_scores*.csv are NOT in the shared tier on satellite hosts (confirmed again on idc02) — full set_investor_flow_dig.py can't rerun off tony-dell; regenerate per-section via module imports (wayback_daily/monthly_foreign_flow/settrade_flow need no jump files)."
  - "A dispatch CAN land a file in the shared tier: git add -f a small artifact into experiments/gold-thb-usd-causality/data/ (tracked study outputs already live there past the data/ ignore); merge -> exec-checkout pull -> nightly chaba-data-sync rsync puts it in $DATA_DIR <=24h. Documented in docs/ssot/jobs/trading/2026-12-29-set-investor-flow-spec-gap-remainder.yml."
  - "Spec-gap remainders: before re-running, diff the parent's declared partials against what its follow-up cards already own — OPS-3588 (filed by the parent dispatch itself) covers this card's entire residual path; the only real new work was the untested local/proprietary wayback cells + the tier-landing trick."
  - "Worktree-local python has no pandas on idc02 — python3 -m venv tmp-venv && pip install pandas numpy scipy takes ~1min and keeps everything inside the worktree."
