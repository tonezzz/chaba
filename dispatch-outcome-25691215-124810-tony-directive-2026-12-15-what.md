# Dispatch outcome — strategy-scoreboard-unified-benchmark-re-f75fd8

## What was built

`scripts/vi-scoreboard.py` — read-only unified scoreboard answering
Tony's 2026-12-15 directive ("what does our VI strategy say about the
market so far, how accurate? how to eval/benchmark?"). It rolls up:

- `docs/reports/vi-paper-ledger.json` — VI TH book v1 (live selector)
  plus the 6 SHADOW_VARIANTS as pending-seed rows (ledger['shadow']
  not yet seeded; PROMO_* bar + promotion_review imported from
  vi-paper.py so criteria can't drift)
- `docs/reports/vi-us-paper-ledger.json` — US shadow book
- `~/set-eval/paper/{ledger,summary}_*` — MAI dual-mom insample+oos
  (+mtf-g0), PIT mom6 factor insample/oos/oos-liqgate, stock
  dualmom/trend insample, sector mom12 + global-overlay
- `~/gold-eval/paper/{ledger,summary}_*` — gold XAU/THB tracks
  (adjacent program, included for a unified board; strategy % is an
  approximation, labeled as such)
- latest `docs/reports/vi-verdict-report-*.json` — verdict calibration
- `strategy-registry.json` — lifecycle status per family

Report sections per spec: headline, all-variants table, in-sample vs
forward split (never mixed), verdict calibration, kill/promotion
distance-to-bar, method + optional weekly-job proposal.

## Result

First report generated: `docs/reports/vi-scoreboard-2026-12-15.{md,json}`.

Headline: **"1 of 11 forward-tracked variants ahead of their
benchmark; oldest forward window = 42d."** Only gold `oos-vol` is
ahead (+5.19pp approx). VI TH book −0.15pp over 2d; VI US book and
all set-eval oos tags seeded 2026-12-12/14 are ~flat at 0–2d. VI
shadow books and the `sector-mom12-oos` ledger are pending-seed — the
honest answer today is "too early to tell", which the scoreboard now
makes visible instead of hiding.

Runbook/trail: `docs/ssot/jobs/trading/2026-12-15-vi-scoreboard.yml`.
Not wired to any job (spec: wired nowhere yet; proposal in report §5).

## Verify

```
python3 scripts/vi-scoreboard.py            # rewrites dated report
python3 scripts/vi-scoreboard.py --json-only --no-gold --out-dir /tmp/x
```

Prior-attempt failures were infra (exit=1 in ~5s on rate-limited
hosts), not task failures — nothing to fix there.

## Commits

- `1e83d7a0ca4` feat: vi-scoreboard.py + first report
- `0c79f9a8b98` docs: runbook/trail

lessons:
- set-eval paper ledgers pair `ledger_<key>.csv` with
  `summary_<key>.json` by stem; sector files carry a `ledger_sector_`
  prefix on both sides — strip only the `ledger_`/`summary_` prefix.
- gold-eval `total_pnl_thb` is realized CONVERT pnl only; add
  `final_mtm_thb` for open legs but NOT when `final_pos=FLAT` (mtm is
  a sticky last-trade duplicate there).
- sector `global-overlay` summaries nest stats under
  `overlay_stats`/`bench_buyhold`, not top-level `total_ret_pct`.
- `vi-paper.py` is safely importlib-loadable for SHADOW_VARIANTS /
  PROMO_* / promotion_review — reuse it rather than duplicating the
  pre-registered bar.
