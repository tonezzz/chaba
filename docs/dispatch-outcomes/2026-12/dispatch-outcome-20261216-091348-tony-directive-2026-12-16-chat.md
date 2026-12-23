# Dispatch outcome — daily-trading-loop-pre-open-opportunitie-726e7d

## What changed

Phase 1 of Tony's 2026-12-16 directive (pre-open briefs, post-close
reconciliation, learning loop) — the missing orchestration layer over
the existing `trading-shadow-alerts` job, not a rebuild.

- **`experiments/trading-strategy-eval/daily_loop.py`** (new, ~1100
  lines) — two modes:
  - `brief` (~08:45 ICT timer): one `kind=plan` journal record per
    active registry strategy (status incubate-paper|candidate — 6
    strategies) with {what, when, why=which conditioners fired,
    method=strategy id, invalidation}; explicit NO-OP plans
    ("flat — regime gate down"), never silence. Regime inputs: SET
    mom6_126d, SET trailing-6m month-end regime (authoritative = last
    set-sector-paper ledger row), MAI dual-momentum conditioners via
    `score_wave1.load_mai`.
  - `reconcile` (~17:30 ICT timer, `after=set-intraday-collect`):
    marks every open journal position at today's close
    (set_intraday 1h → EOD → stored → unmarked) into `marks.jsonl`
    (`trading-daily-marks/v1`), re-checks the morning's plans against
    post-close regime, classifies closures
    {hit|miss|invalidated} + attribution
    {signal|regime-flip|data|administrative}, computes the per-strategy
    scoreboard (hit rate, mean net vs benchmark net of the same
    0.15%/side cost), appends one `kind=reconcile` record per day.
    `/publish` milestone ONLY on material deviation — quiet days stay
    journal+wiki+ChabaGold (noise policy).
  - Both modes post to ChabaGold Telegram via
    `tg_send.send_gold_bot()` (relay fallback :8919 thread 287
    project=gold-trade) per the card's routing directive, and refresh
    the shared Reports journal wiki page.
- **`experiments/trading-strategy-eval/shadow_alerts.py`** (extended) —
  `MARKS_SCHEMA`, `journal_read`, `marks_append/marks_latest/
  overlay_marks`, `eod_mark`; `_fold_journal` now only promotes
  position-family records to `kind=position` (plan/reconcile keep
  their kind — previously any status=closed record was promoted);
  `render_journal_page` gains "Daily plan" + "Daily reconcile +
  scoreboard" sections; `main()` overlays stored daily marks onto
  panel marks so the wiki 'last' column never regresses.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — `trading-daily-brief`
  (08:45, `after=trading-shadow-alerts.service`) and
  `trading-daily-reconcile` (17:30,
  `after=set-intraday-collect.service`), both `condition_path` on
  daily_loop.py, `emit_run`, `persistent`.
- **`systemd/generated/tony_dell/trading-daily-{brief,reconcile}.{service,timer}`**
  — rendered units (committed = install evidence per job-card rules).
- **`docs/ssot/jobs/trading/2026-12-16-daily-trading-loop.yml`** —
  runbook/spec trail.

## Result / verification

Live first runs on tony-dell against production
`~/set-eval/shadow-alerts` (2026-12-16 ~09:29 ICT, rc=0 both):

- brief: 6 plan records appended (journal.jsonl now 27 lines:
  10 entry + 10 exit + 6 plan + 1 reconcile); ChabaGold TG
  message_id=24; `/publish` evt-7bbfbabf95355a77 board+telegram
  (tg:393 SET stocks topic)+json delivered; wiki revid 1910.
- reconcile: reconcile record + 10 bootstrap closures; ChabaGold
  message_id=25; `/publish` evt-95102a449ac80eec delivered with the
  telegram sink correctly suppressed by the 600s noise throttle;
  wiki revid 1911.
- 2026-12-16 was a genuine all-flat regime day (SET mom6 -7.8%,
  regime6m -9.4%, ledger regime_up=0, MAI below SMA200) — the NO-OP
  path is the verified path.
- Units installed via `render-jobs.py --install` on tony-dell:
  `trading-daily-brief.timer` + `trading-daily-reconcile.timer` both
  **enabled/active** (`systemctl --user list-timers`: next fires
  2026-12-17 08:45 / 2026-12-16 17:32 ICT). `condition_path` skips
  service runs until `daily_loop.py` lands in the exec checkout via
  merge + chaba-repo-sync — today's 17:32 reconcile will skip by
  design; the manual run above is the documented first-run rc=0.
- Wiki render verified against the real journal: folded kinds
  {position:10, plan:6, reconcile:1}, all sections present.

## How to verify

- `ssh tony-dell 'systemctl --user list-timers trading-daily-*'` —
  both active/enabled.
- `ssh tony-dell 'tail ~/set-eval/shadow-alerts/journal.jsonl'` —
  plan + reconcile records with schema
  `trading-opportunity-journal/v1`.
- Wiki page `Reports:Trading-Strategy-Evaluation-Program/Journal`
  (pageid 529) — "Daily plan" + "Daily reconcile + scoreboard"
  sections.
- ChabaGold TG messages 24/25 (2026-12-16).
- After merge+sync: tomorrow's 08:45 brief fires for real; check
  `~/set-eval/daily-loop.log` on tony-dell.

## Not done (explicitly deferred)

- Phase 2 intraday tracking (~12:45/16:00) — new mode in same file.
- Phase 3 weekly learning digest (Sunday) — promote/retire threshold
  flags for Tony decision, never auto-promote.
- First scheduled timer fire post-merge (condition_path skip until
  then is by design).

lessons:
- `_fold_journal` promoted ANY status=closed record to kind=position — new journal kinds (plan/reconcile) must be excluded explicitly or they pollute position tables/scoreboards.
- board-api `/publish` noise throttle suppressed the reconcile's telegram sink ("notified set-stocks 16s ago") — material-deviation gating + sink throttling compose correctly; don't treat suppressed as failure.
- Two jobs sharing one wiki page need separate dedupe hashes — keep loop_state.json (job-owned) rather than writing state.json (shadow-alerts-owned) to respect field ownership.
- set_intraday filenames are `<sym>_bk_<interval>.csv` with sym lowercased (^SET.BK→set_bk, ^MAI.BK→mai_bk); journal ticker→file mapping is `_BK` suffix + lowercase, with EOD/stored-mark fallbacks for non-universe names (e.g. MRDIYT).
- render-jobs `--install` + `condition_path` is the clean pre-merge pattern: timers go active immediately, services skip until the script lands via chaba-repo-sync — gives install evidence without touching the exec checkout.
