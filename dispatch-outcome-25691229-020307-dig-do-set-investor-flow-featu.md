# Dispatch outcome — set-investor-flow-direction-dig-072c65

## What was done

Re-verified the data landscape and ran every feasible variant of the
specced investor-flow direction study. **Core finding: the specced
per-stock daily flow join is data-blocked** — no daily per-stock
investor-flow history exists in the tier (re-confirming the 2026-12-28
pivot comms on this card). All flow surfaces are market-level
aggregates or forward-only accrual that began 2026-12-18.

Ran and reported:

- **Monthly foreign trade** (set-foreign-trade.csv, n=383 months
  1995→2026-11) vs equal-weight basket fwd 1/5/10d returns at three
  publication-honest timings (mom_end look-ahead reference, pub15
  realistic ~2wk lag, lag1 conservative). Weak positive pooled IC at
  pub15 (fz24: +0.158/+0.104/+0.091 at fwd1/5/10d) but per-year IC sign
  is ~coin-flip (14–22 of 31–32 yrs positive) — consistent with the
  prior OPS-2625 NULL that forward correlation is return
  autocorrelation, not flow information.
- **Wayback daily investor-type** (n=27 days, ~5 clusters): large ICs
  (+0.48 fwd5 / +0.71 fwd10 foreign-net) — recorded as anecdotal,
  cluster-confounded.
- **NVDR per-stock flow** — first per-stock flow data ever accrued
  (6 sessions × ~490 syms): fwd1 IC ≈ 0.00–0.05 nil, fwd5 negative.
  Jump-conditioned cuts (jump-score terciles on the 29 scored names,
  plus big-move-day conditioning on the full cross-section): flow does
  NOT resolve jump direction — sign-agree 0.28–0.40 vs 0.5 null;
  high-jump subset if anything contrarian (+7bp netbuy vs +67bp
  netsell fwd1, n≈50 — noise).
- **Short sales + settrade_flow**: 6 and 2 sessions respectively —
  noise, collectors accruing.

## Deliverables

- `docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.md`
- `docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.json`
  (committed next to the report — the shared tier is read-only for
  dispatches; JSON is durable in-repo)
- `experiments/trading-strategy-eval/set_investor_flow_dig.py`
  (reproducible, rerun when NVDR history matures)
- Follow-up card **OPS-3588** `set-flow-backfill-and-tier-sync`:
  run `--backfill-nvdr` (~1mo) / `--backfill-short` (~6mo) on
  tony-dell, mirror `set_flow_daily*.csv` +
  `set-investor-type-monthly-trs.csv` into the shared tier, verify the
  three accrual jobs are firing. Retest trigger documented: rerun the
  dig at ≥~60 NVDR sessions (~2027-03).

## Verdict

Direction-signal candidate: **UNPROVEN — data-insufficient, not
refuted.** No evidence investor flow predicts direction at any horizon
tested; the powered monthly test shows only the already-known
autocorrelation artifact. The pivot direction features (pos_range etc.)
remain the only validated directional family. Advisory only; no
trading action taken.

## Verification

```bash
python3 experiments/trading-strategy-eval/set_investor_flow_dig.py \
  --data "$DATA_DIR/gold-thb-usd-causality/data" \
  --out /tmp/out.json   # ~20s, reproduces the committed JSON
```

spec_coverage:
  - item: "net foreign/institutional/local buy-sell pressure (level + change + z-score vs trailing year) vs fwd 1d/5d/10d returns on set_pit_stocks panel"
    status: partial
    note: "per-stock daily flow history does not exist (verified inventory in report §1); ran market-level monthly foreign flow (level/change/z12/z24) vs basket fwd 1/5/10d + per-stock NVDR level/change for the 6-day window; trailing-year per-stock z impossible with 6d history"
  - item: "decile lift, Spearman IC"
    status: done
    note: "all feasible cells report Spearman IC + top-bottom decile spread (JSON cells)"
  - item: "conditioned on jump scores (does flow resolve jump direction?)"
    status: done
    note: "jump-score tercile cuts on NVDR window (n~50/subset) + big-move-day full-cross-section cut; verdict: does not resolve direction (sign-agree 0.28-0.40)"
  - item: "Deliverable: docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.md + JSON in shared tier"
    status: partial
    note: ".md + .json committed in docs/reports/trading-strategy-eval/; tier is read-only for dispatches so JSON lives in-repo (durable); noted in report"
  - item: "Advisory only"
    status: done
    note: "no trading action; research dig only"

lessons:
  - "The tier mirror lags canonical-checkout-only files: set_flow_daily.csv, set_flow_monthly_api.csv and set-investor-type-monthly-trs.csv exist on tony-dell exec checkout but were absent from $DATA_DIR — check both locations before declaring a series missing (carded OPS-3588)."
  - "fetch_set_market_live.py already has --backfill-nvdr (~1mo) and --backfill-short (~6mo) flags — the 6-day NVDR window is a choice of accrual start, not a hard API limit; backfill converts this dig's NULLs into a real test in weeks."
  - "Monthly flow ICs look positive (+0.10-0.16) until you split by year — pooled Spearman on serially-correlated monthly features is era-confounded; always report per-year sign alongside pooled IC (OPS-2625 showed the mechanism: return autocorrelation)."
  - "board-api /card-set needs a reason field and the write lock saturates under load — retry after ~10-30s rather than assuming failure."
