# Dispatch outcome — edge-exhaust-mai-ord100-paper (OPS-1717)

Card: `edge-exhaust-mai-ord100-paper` — register `mai-ord100-flat` + start
forward paper accumulation (JOB card, install evidence required).
Branch: `dispatch/25691219-045553-job-card-merged-to-master-is-n`,
commit `8bef3741542` (7 files, +398). Not pushed — dispatcher merges.

## What changed

1. **Registry** — `experiments/trading-strategy-eval/strategy-registry.json`:
   new `mai-ord100-flat` entry, `status: candidate` (not incubate-paper).
   Universe = MAI ordinal signal -> PIT SET100-SET50 EW basket (same
   mapping as mai-ordinal-basket). Evidence points at
   `docs/reports/edge-exhaust/mai-ordinal-basket-2026-12-15.{md,json}`;
   caveats recorded verbatim per spec (in-sample same-regime transfer,
   crisis-alpha concentrated in drawdown years, complementary to
   dual-mom ~54% vs ~26% exposure, combined book noted not built).

2. **Paper machinery** — new sibling script
   `experiments/gold-thb-usd-causality/live/mai_ord100_paper.py`.
   Chose the spec's documented fallback: `set_paper_trade.py` is
   single-index dual-mom-shaped (`load()` reads mai+usd_thb only,
   `run()` iterates one px series) while ord100 needs the full PIT
   basket pipeline. The script imports `mai_ordinal_basket` and reuses
   its functions verbatim — `letters_for` (a=3, trailing-252d z terciles,
   shift(1)), `trigger_masks` '100', `load_tr_panel`, `build_elig`,
   `basket_returns`, `exposure_from_triggers`, `clip_start`,
   `CostLookup`, `simulate`, `metrics` — so the letter construction and
   basket mapping are literally the eval's code, not copies.
   Emits `~/set-eval/paper/ledger_{tag}_ord100.csv` +
   `summary_{tag}_ord100.json` in set_paper_trade column conventions
   (date, px, letter, trig100, pos, action, mtm_pct, eq).
   One deliberate deviation: `month_ends` spans the whole warm window
   rather than only >= --from, so the BoP cohort active at the forward
   boundary is defined (no dead zone at activation).

3. **Daily job** — `set-ord100-paper` in `ssot.jobs.yml` (tony_dell,
   `on_calendar '*-*-* 07:55:00'`, persistent, timeout 15m,
   `condition_path` on the script). Exec chain: rebuild
   `data/set_pit_stocks_tr` via `build_total_return.py --panels
   set_pit_stocks --breaks <committed series-breaks.json>`, then
   `mai_ord100_paper.py --from 2015-06-01 --tag insample` and
   `--from 2026-12-19 --tag oos`. Rendered units committed under
   `systemd/generated/tony_dell/`; catalog `jobs.tony_dell.yml`
   regenerated (also absorbed two pre-existing stale-catalog drifts —
   expected per render convention).

4. **Install evidence (done-when)** — on tony-dell:
   `systemctl --user is-active set-ord100-paper.timer` = **active**,
   `is-enabled` = **enabled**, next elapse 2026-12-19 07:59 +07.
   `systemctl --user start set-ord100-paper.service` = rc=0, skipped by
   `ConditionPathExists` (script lands via merge -> chaba-repo-sync —
   the standard pre-merge install pattern). Manual script runs: insample
   rc=0 -> `ledger_insample_ord100.csv` 2808 rows
   (+195.45%/SR 0.81/maxDD -31.4%/exposure 53.0%/41 round-trips vs eval
   +182.1%/0.80 — delta is the extended 2015-06 start + fresher data);
   oos run rc=0 with "no rows >= --from yet" (correct — activation
   2026-12-19, data through 2026-12-17, weekend). Currently inside an
   active '100' flat window (flat since ~2026-12-11) so oos starts FLAT.
   `jobs-render-drift.py --repo-only` = 1 ok 0 fail;
   `render-jobs.py --check` = OK 531 jobs.

5. **Data repairs done on-host (gitignored artifacts, not repo edits)**:
   rebuilt `data/set_pit_stocks_tr` via build_total_return.py (~2m38s,
   events_applied=5792 identical to original build) and
   `data/cost-model-v2/cost_panel.pkl` via cost_model_v2.py (medians
   match committed report: all-names 27.1, SET100-only 22.6 bps). Both
   were one-off artifacts lost with cleaned worktrees — the _tr panel
   is now refreshed daily by the new job; the cost panel is a static
   calibrated model (rebuild manually if stale).

## Verify

- `systemctl --user list-timers set-ord100-paper.timer` on tony-dell.
- `tail ~/set-eval/paper/ledger_insample_ord100.csv` and
  `summary_insample_ord100.json`.
- Post-merge + repo-sync: `systemctl --user start
  set-ord100-paper.service` should run the full chain rc=0;
  `ledger_oos_ord100.csv` appears after the first trading day >=
  2026-12-19 lands in the morning refresh.
- Job trail: `docs/ssot/jobs/experiments/2026-12-19-set-ord100-paper.yml`.

## Lessons

- `set_pit_stocks_tr` and `data/cost-model-v2/cost_panel.pkl` are
  gitignored one-off build artifacts, NOT refreshed by any job — any
  forward ledger depending on them must chain its own rebuild
  (build_total_return.py ~2.6min for the set_pit_stocks panel) or it
  silently marks stale prices.
- For forward paper ledgers, compute `month_ends`/elig over the whole
  warm window, not just >= --from — otherwise the cohort active at
  activation is undefined and the first ~month of the oos ledger is a
  dead zone (the eval's >=start convention is fine for backtests,
  wrong for going-forward books).
- Sibling-script fallback was correct: set_paper_trade.py's
  load()/run() assume a single-index px/mom6m frame; bolting a
  basket-pipeline strategy inside would have been worse than the
  spec's documented fallback.
