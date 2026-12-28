# Dispatch outcome — gold-gc-f-volume-refresh-wire (2026-12-28)

Card `gold-gc-f-volume-refresh-wire` (OPS-2437 follow-up), dispatch
`20261228-151934-found-during-gold-jump-hazard-` on mn01. Commit
`f2be0b04efe` on `dispatch/20261228-151934-found-during-gold-jump-hazard-`
(7 files, +212/-29). Not pushed — dispatch close-out merges.

## What changed

**Option (a) implemented** — volume flows through the existing daily
chain, one fetch, no second Yahoo dependency:

- `experiments/gold-thb-usd-causality/collect.py`
  - `_fetch_chunk` now extracts `quote.volume` into each bar
    (`{o,h,l,c,v}`); harmless extra key for all other series.
  - Two new `SERIES` kinds/consumers on the SAME shared GC=F fetch:
    - `gc_f_daily_vol.csv` — `date,volume` (paper_trade vol5 overlay)
    - `gc_f_daily_ohlcv.csv` — `date,o,h,l,c,volume` (refreshes the
      frozen eval_vah_daily cache that benchmark.py `sig_vah_daily`
      and the jh_*/eval_vah_daily fallbacks read)
  - `GC_F_FILES = XAU_PAIR + aux two`; `_xau_shared_bars` →
    `_gc_f_shared_bars` scans all four for staleness/missing; any
    missing member triggers the one-time deep fetch since 2014-01-01,
    then windowed catch-up like everything else.
  - Legacy tz-stamped keys in gc_f_daily_ohlcv.csv
    (`2000-08-30 04:00:00+00:00`) normalize to `YYYY-MM-DD` on merge —
    verified zero duplicate dates, full 2000+ history preserved.
  - Bad-print guard: `kind=="vol"` skipped (volume legitimately
    swings >15%/day); `ohlcv` joins the GC=F >15%-reject branch with
    close read at index -2.
- `live/paper_trade.py` — vol source prefers
  `LAB/gc_f_daily_vol.csv` (the collect.py-refreshed file), falls back
  to `EV/gc_f_daily_vol.csv` (frozen manual cache) so hosts without
  the new file keep prior behavior. Docstring updated.
- `live/vol_check.py` — same LAB-first preference (hardcoded paths).
- `eval_mtf.py` — comments corrected: vol5 will now be populated in
  checkout data, but no variant passes vol gates so results unchanged.
- `research/jh_volume_tiers.py` — `load_volume` cache fallback chain
  gains `data/gc_f_daily_vol.csv`.
- `docs/ssot/infrastructure/ssot.jobs.yml` — gold-thb-usd-lab note
  records the two new files + refresh path (note text only, no unit
  changes — existing 06:30/06:45 jobs pick this up via repo sync).
- `docs/ssot/jobs/lab/2026-12-28-gc-f-volume-refresh-wire.yml` —
  decision/verification trail.

## Ledger-gap decision (spec asked to decide)

**Self-healing replay — no backfill-restart needed.** gold-paper-trade
reruns `paper_trade.py --from 2026-11-01` daily and rewrites
`ledger_{oos,oos-vol}.csv` + trades/summary in full each run. Once
`data/gc_f_daily_vol.csv` covers 2026-12-08→present (first collect.py
run backfills via the deep fetch), the next 06:45 replay re-gates the
contaminated window automatically — trades that fired ungated simply
won't exist in the rewritten ledger. **Residual:** forecast_ledger
predictions dedupe on `pt:oos-vol:<date>`, so the ungated daily preds
already recorded ~2026-12-12→deploy persist and will be scored as
oos-vol calls — annotated in the jobs doc + card comms; append-only,
rewriting history would be worse.

## Verified

- Live Yahoo `_fetch_chunk('GC=F')`: 55 bars through 2026-12-28, volume
  on every bar, zero nulls.
- Temp-dir end-to-end (collect.DATA monkeypatched, seeded with
  worktree xau pair + tier gc_f_daily_ohlcv.csv): vol file created with
  3266 rows (2014-01-02→2026-12-28); ohlcv cache 6593→6607 rows through
  12-28, zero dupes; xau pair +1 row each; second run windowed 27-bar
  fetch, added=0 (idempotent).
- `paper_trade.load()` (uv pandas) on merged data: vol5 populated for
  every Dec session (0.61–0.95, previously NaN since ~12-12);
  `run()` — oos 2 BUYs/1 RT (−4787.7 THB) vs oos-vol 1 BUY/0 RT — the
  vol gate discriminates again.
- Pre-commit SSOT validation + optimize gate: PASS.

## How to verify post-merge

1. After merge + tony-dell `chaba-repo-sync` lands the commit, next
   06:30 `gold-thb-usd-lab` run: `tail -3
   ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/gc_f_daily_vol.csv`
   should end at the run date; `gc_f_daily_ohlcv.csv` tail likewise.
2. Next 06:45 `gold-paper-trade` run: `~/gold-eval/paper/ledger_oos-vol.csv`
   shows gated behavior for 2026-12-12+ again (diff vs ungated window
   expected — that IS the fix); `vol5` column non-empty in Dec rows.
3. `journalctl --user -u gold-thb-usd-lab.service` shows
   `gc_f_daily_vol.csv: GC=F ... added=N` on the first run.

spec_coverage:
  - item: "GOAL: volume data flows through the daily chain again"
    status: done
    note: "collect.py shared GC=F fetch now emits volume daily into data/gc_f_daily_vol.csv + refreshes gc_f_daily_ohlcv.csv; live-verified end-to-end on mn01; lands on tony-dell via repo sync + existing 06:30 job — no new unit needed"
  - item: "Option (a): extend collect.py GC=F fetch to emit volume (new transform or third XAU_PAIR consumer writing a vol csv into experiment data/, then point paper_trade EV at it or copy)"
    status: done
    note: "implemented as recommended — new 'vol'/'ohlcv' transforms + GC_F_FILES shared consumers; paper_trade points LAB-first at data/gc_f_daily_vol.csv with EV fallback (the 'point at it' variant, no copy drift)"
  - item: "Option (b): standalone refresh job for ~/gold-eval/data/gc_f_daily_vol.csv"
    status: done
    note: "not chosen — (a) was the card's recommendation and is what shipped; (b) would add a second Yahoo dependency the card argued against"
  - item: "decide whether to backfill-restart the oos-vol comparison window or annotate the ledger gap"
    status: done
    note: "decided: self-healing full-replay (no restart needed for paper ledgers) + annotate forecast-ledger gap — documented in jobs/lab yml + card comms"
  - item: "OBSERVATIONAL/paper only — no live-trading change"
    status: done
    note: "no trading surface touched; paper_trade is the paper ledger; ssot.jobs.yml edit is note-text only, no unit/env changes"

lessons:
  - "load_csv() returns ({}, []) for missing files — the header slot is a dict and the rows slot a list; normalizing/iterating the rows value needs an `if ex:` guard or it AttributeErrors on first-run bootstrap."
  - "paper_trade ledgers are full replays (`led.to_csv` overwrites from --from each run) — a stale-input bug self-heals on the next run once the input is fixed; check replay-vs-append before planning a manual backfill."
  - "forecast_ledger dedupes on pt:{tag}:{date} — predictions recorded while an input was broken persist forever; 'the ledger healed' applies to paper ledgers, not the forecast ledger."
  - "Yahoo GC=F volume pre-~2020 is garbage (<1000-contract floor passes ~20-40 d/yr) — a since-2014 bootstrap is as good as deeper for the vol5 overlay; don't spend fetch budget on 2000-2013 volume."
  - "collect.py shared-fetch groups must keep price-kind files out of the vol consumer's guard path — volume >15% daily moves are normal and would spam/fail the XAU_RET_LIMIT reject if the close column index isn't kind-aware (-2 for ohlcv)."
