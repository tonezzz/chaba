# Dispatch outcome — gold-dip-buy-live-scorer-operationalize-059ee7

## What changed

Commit `b0fdb926e3b` on `dispatch/20261228-112807-build-a-live-scorer-that-produ`
(8 files, +812/-7, not pushed):

- **`experiments/gold-thb-usd-causality/live/gold_dip_signal.py`** (new) —
  the live scorer. The walk-forward EVT/HGB machinery was already daily
  in `gold-thb-usd-lab` 06:30 (`research/jump_hazard.py --label
  {up,dn,abs2}` x usd/thb); this consumes its incremental preds ckpts.
  Per leg it computes `p` (dn_AB_combined_h5_hgb OOS prob), a
  trailing-252d percentile `score` (jump_hazard.trailing_pct — PIT-safe
  stand-in for the study's full-sample decile), `ret5` =
  `expm1(5d sum of hazard-csv log rets)` (== `px.pct_change(5)`, the
  study's exact def), and `fired = score>=0.9 AND ret5<-0.03`.
  Outputs under `~/gold-eval/forecast/`: `gold_dip_state.json` (latest
  per leg + mode + recent fires), `gold_dip_signal.jsonl` (full-history
  rows, rewritten idempotently), `gold_dip_shadow.jsonl` (append-only
  would-have-fired events deduped by leg+date, retro backfilled),
  `gold_dip_meta.json` (first_run + 14d shadow clock). Current-date
  fires record a `GOLD-DIPBUY` forecast-ledger prediction with the dip
  ladder in `forecast.levels`; retro fires never hit the ledger.
- **`live/forecast_report.py`** — `render_md` gains a "Gold dip-buy"
  section (rule/evidence, shadow-live badge, per-leg state table,
  armed ladder resolved to USD/BG + THB/BG off `gold_market()`, recent
  fires); `render_tg` emits a compact `GOLD-DIPBUY <LEG> <date> dn5 <pct>
  ret5 <pct> — buy -1/-2/-3% rungs (5BG clip)` line only when
  `mode=="live"` and a leg's latest row is fired+fresh.
- **`live/forecast_ledger.py`** — `DIRECTION_OF += GOLD-DIPBUY->up`.
- **`theories.json`** — `gold-dip-conditioned-accumulate` entry
  (status shadow, spec 2026-12-28.1, horizons 5d/10d/21d).
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — `gold-forecast-eval`
  exec chain runs `gold_dip_signal.py` second (after advisor_emit,
  before forecast_resolve/report); note updated;
  `systemd/generated/tony_dell/gold-forecast-eval.service` regenerated.
- **`experiments/trading-strategy-eval/strategy-registry.json`** —
  `gold-dip-conditioned-accumulate` candidate -> `incubate-paper` with
  live_scorer note + shadow-window blocker.
- **`docs/ssot/jobs/lab/2026-12-28-gold-dip-conditioned-scorer.yml`** —
  runbook/verification trail.

## Design decisions

- **Scorer = consumer, not new trainer.** The card's "same
  walk-forward EVT/HGB machinery as jump_hazard.py" already runs daily
  for both legs; rebuilding it would duplicate ~500 lines and drift.
  `gold_dip_signal.py` reads the preds ckpts + hazard CSVs — the daily
  probs ARE produced by that machinery.
- **Top-decile approximation.** The study ranked probs against the
  full sample (unknowable live); the scorer uses trailing-252d pct
  >=0.90, same window/minp convention as the hazard CSV `score_*`
  columns. Membership differs somewhat (170 retro fires vs study n=105)
  — documented in code, state.json, and the job doc.
- **Shadow-first mechanics.** `gold_dip_meta.json` stamps first_run;
  mode=shadow for 14 days. During shadow: report.md shows fires tagged
  SHADOW, TG gets nothing, but ledger predictions still record+resolve
  (that IS the shadow evidence). Promotion is time-based, not
  fire-gated — at ~3 fires/yr a fire-gated clock could stall for months;
  daily `gold_dip_signal.jsonl` rows are the pipeline-health proof.
- **Ladder.** -1.0/-2.0/-3.0% buy rungs, weights 0.4/0.3/0.3 on 5 BG —
  deeper than ACCUMULATE's 0/-0.4/-0.8% per spec ("deeper rungs than
  ACCUMULATE"), justified by the capitulation-bounce conditioning.
- **Both legs scored.** THB-leg backtest evidence is weaker (n=110,
  win5 0.555 vs USD 0.61) — the scorer emits both but the report/job
  doc flag THB as extension; ledger predictions on XAU_THB_BG will show
  replication live.

## Verification

Staged run on tony-dell (`/tmp/diptest`, all outputs + ledger dir
redirected — production `~/gold-eval` untouched):

- Both legs scored through signal date 2026-12-27 (hazard_age 1d):
  USD p=0.055 score=57.5% ret5=-0.8% no fire; THB p=0.018 score=42.9%
  ret5=-1.4% no fire. mode=shadow, promotes 2027-01-11.
- `gold_dip_shadow.jsonl` backfilled 170 retro fires (usd 88, thb 82);
  re-run idempotent (line count + signal.jsonl md5 unchanged).
- `_dip_md` renders the full section incl. resolved ladder
  ($1,706/1,689/1,672 USD-BG; ฿58,045/57,459/56,872 THB-BG at the
  2026-12-27 mark); `_dip_tg` returns the GOLD-DIPBUY line in live mode,
  None in shadow — both exercised with fabricated state.
- `record_prediction` with action=GOLD-DIPBUY writes a well-formed
  prediction (direction up, forecast.levels ladder, dedupe_key).
- `py_compile` clean on all touched live/ scripts; theories.json +
  strategy-registry.json parse; jobs YAML passes pre-commit SSOT
  validation; `scripts/render-jobs.py` regenerated the unit (diff =
  ExecStart only).

## How to verify after merge

1. Merge lands -> tony-dell `chaba-repo-sync` pulls -> the
   `gold-forecast-eval.service` ExecStart picks up `gold_dip_signal.py`
   (unit reinstall per standard job flow — no manual deploy done here).
2. Next 08:10 ICT run: `tail ~/gold-eval/forecast/cron.log` shows the
   `gold_dip_signal` digest line; `~/gold-eval/forecast/gold_dip_state.json`
   exists with `mode: shadow`, `promote_after` = first_run+14d.
3. `report.md`/CMS gains the "Gold dip-buy" section; TG digest shows no
   GOLD-DIPBUY line while shadow.
4. On a fire: `gold_dip_shadow.jsonl` gains a non-retro entry +
   `predictions.jsonl` a `GOLD-DIPBUY` row that resolves at 5d/10d/21d.

## spec_coverage

- item: "live scorer producing daily dn_h5 (and up/abs2) probabilities for gold_THB + gold_USD using the same walk-forward EVT/HGB machinery as research/jump_hazard.py"
  status: done
  note: "gold_dip_signal.py consumes the daily jump_hazard preds ckpts (the machinery itself already runs 06:30 daily for up/dn/abs2 x usd/thb); emits per-leg dn_h5 p + score + ret5 + ctx up/dn/abs2 h5/h1 probs into gold_dip_signal.jsonl/state.json — verified through 2026-12-27 on tony-dell."
- item: "Inputs through 2026-12-24 exist in lab data/"
  status: done
  note: "exec checkout data actually fresher (through 2026-12-27); scorer reads whatever the daily job last wrote, stale-guarded at >4d."
- item: "Output: append to forecast trail_state or a preds jsonl the forecast_report/advisor can read"
  status: done
  note: "gold_dip_signal.jsonl (full-history preds) + gold_dip_state.json (latest state) under ~/gold-eval/forecast — forecast_report reads state directly; chose jsonl+state over trail_state append since the scorer is not a trail variant."
- item: "wire the conditioned rule: dn_h5 top-decile AND ret5<-3% -> emit GOLD-DIPBUY hint in TG desk digest + report.md with suggested ladder (deeper rungs than ACCUMULATE)"
  status: done
  note: "rule fires per leg; report.md section + resolved -1/-2/-3% ladder (deeper than ACCUMULATE 0/-0.4/-0.8%); TG desk-digest line gated on mode==live per shadow-first clause."
- item: "Shadow-first: log would-have-fired signals for 2 weeks before any UI promotion"
  status: done
  note: "gold_dip_meta.json 14d clock -> mode flips live; shadow.jsonl logs all fires (170 retro backfilled); TG suppressed until live; ledger predictions record during shadow as the scored evidence."
- item: "Register as strategy gold-dip-conditioned-accumulate (already in strategy-registry.json)"
  status: done
  note: "registry updated candidate->incubate-paper with live_scorer evidence; theories.json entry added for ledger/report registry."

## lessons

- The "live scorer" the card asked for already existed upstream —
  `research/jump_hazard.py` runs daily in gold-thb-usd-lab; the real
  gap was a consumer. Check the daily job chain before rebuilding
  walk-forward machinery.
- Study decile ranks are full-sample (not PIT); the live equivalent is
  the hazard CSVs' own trailing-252d `score_*` convention — membership
  differs (170 vs 105 fires), document the approximation.
- `xau_ret`/`xaut_ret` in hazard CSVs are LOG returns — ret5 =
  `expm1(rolling(5).sum())` reproduces `px.pct_change(5)` exactly.
- forecast_resolve already resolves `forecast.levels` ladders — dip-buy
  rungs ride the existing mechanism, no resolver changes needed.
- Job-doc YAML: a verification block needs `key:` with empty value +
  nested map — `key: >` folded scalar swallows the nested keys.
