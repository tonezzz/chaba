# Dispatch outcome — portfolio-pulse-unified-venues-suggestions (attempt 2, verify_only)

## What this run was

Attempt 1 died in ~4s (exit=1, no work product) — an infrastructure-level
crash before the session could act, not a code failure. This attempt is a
`task_class=verify_only` pass: the card's spec was already implemented and
shipped to master by the 2026-12-15 devin session (commits through
`d6be41dbbf8`, plus follow-ups `88c59922c06`, `f2411c62bca`, `6f26e1b9f48`).
No code changes were needed; this run verified real state on tony-dell.

## Verified state (all checked live, not from memory)

- **Phase A — unified pulse: DONE.** `scripts/portfolio_pulse.py` +
  `scripts/portfolio-pulse-commit.sh` exist; `portfolio-pulse` job declared
  in `docs/ssot/infrastructure/ssot.jobs.yml` (daily 07:15, host tony_dell,
  persistent). `portfolio-pulse.timer` installed under
  `~/.config/systemd/user/`, next elapse today 07:15. Fresh run in this
  worktree (`--out-dir /tmp --no-tg`) produced a complete
  `portfolio-pulse-2026-12-26.{md,json}`: real money (51 BG @avg $2,117,
  KAsset funds @NAV, cash across 9 accounts, SET equity via
  `settrade-aihub-streaming` 3 positions ~฿156k, total ~฿4.16M), paper
  books (VI-TH NAV ฿998k kill=alive, VI-US NAV $102k 14 names, scoreboard
  headline), signals (gold bias HOLD + hazard table, SET buy-zone 9 names
  + hostile-regime warning, advisor benchmark). TG glance card confirmed
  posting (`tg-sent msg=827` in journal 2026-12-25 19:28).
- **Phase B — ladders: DONE.** `signals.set_suggestions` emits tranche
  bids (-3/-6/-9%) / offers (+3/+6/+9%) for BOTH the screen buy-zone list
  (9 names) and VI-TH holdings (6 names) — the answered "both" decision.
  Verified rendering real prices (e.g. AWC 2.98 → bids 2.89/2.80/2.71).
  VI book state surfaced via `paper_books` (holdings, NAV vs bench, kill
  streaks, VI-US names + last picks with scores).
- **SET live sync (answered "build now"): DONE.** `settrade-email-sync`
  timer active; last run 2026-12-25 06:47 rc=0 (59 msgs scanned, positions
  rebuilt ~฿156,967). `tns-estatement-positions.py --if-new` runs first in
  the pulse chain.
- **eToro:** disclosed exclusion (catalog only, no account access) — per
  spec constraints.

## Issue found during verification — already fixed upstream

The 2026-12-24 and 2026-12-25 07:18 job runs failed with
`KeyError: 'n_held'` in `render_md` (job-runs.jsonl rc=1). Root cause:
source-string dispatch missed `settrade-aihub-streaming`. Fixed by
`6f26e1b9f48` (dispatch on `accounts` shape), verified live 12-25 19:28
(rc=0, report committed+pushed). I re-verified the fixed code path today —
clean run. **Known gap:** no `portfolio-pulse-2026-12-24.*` report exists
(the pre-fix crash day); deliberately not backfilled since the script
reads current state files and a retro-dated report would carry today's
marks. `portfolio-equity` curve simply skips the missing day.

Earlier rc=128 failures (12-16..12-20, ~5s) were in the commit/push step
(git-safe-push races); reports for those dates did land via later runs.

## How to verify

- `systemctl --user list-timers | grep portfolio-pulse` on tony-dell —
  armed, daily 07:15.
- `ls docs/reports/portfolio-pulse-2026-12-2{3,5}.{md,json}` — committed
  daily reports.
- `journalctl --user -u portfolio-pulse.service --since today` after
  07:15 — expect rc=0.
- `python3 scripts/portfolio_pulse.py --out-dir /tmp/x --no-tg` —
  reproduces the report without TG side effects (needs
  `experiments/gold-thb-usd-causality/data/{set50_stock_screen.json,
  jump_hazard_*_abs2.csv}` — symlink from `$DATA_DIR` in a bare worktree).

spec_coverage:
  - item: "Phase A — portfolio_pulse.py emitting docs/reports/portfolio-pulse-<date>.{md,json} with real-money + paper-book + signal sections"
    status: done
    note: "script + daily 07:15 tony_dell job verified; fresh run today produced all sections populated"
  - item: "Phase A — real money: BG lots/cost/marks, usd_lots+deadline, SET holdings, fund NAV, cash, honest coverage"
    status: done
    note: "SET equity now via settrade-aihub-streaming live book (statement fallback); eToro disclosed-excluded; stale cash flagged"
  - item: "Phase A — paper books consume vi-scoreboard JSON (link not duplicate)"
    status: done
    note: "scoreboard_headline/date consumed; vi-th/vi-us ledgers surfaced; ≤7d lag disclosed in report"
  - item: "Phase A — signal state per venue (gold bias/gate/hazard/sell-window, SET buy-zone+regime, VI adds/trims)"
    status: done
    note: "gold hazard table + bias/sell_window/zone/floor; SET idx_above regime warning; VI holdings+picks surfaced"
  - item: "Phase A — surface: docs/reports committed; TG card (decision: +TG answered)"
    status: done
    note: "reports committed daily via portfolio-pulse-commit.sh; TG glance card on PRJ portfolio-pulse topic 474 (msg=827 verified)"
  - item: "Phase B — generalize gold ladder to per-instrument tranches for SET+VI"
    status: done
    note: "LADDER_BIDS/OFFERS mechanical rungs disclosed as approximation; SET screen buy-zone + VI-TH holdings both get bid/offer ladders"
  - item: "Phase B — SET suggestion universe = both screen buy-zone AND VI-th holdings (answered decision)"
    status: done
    note: "set_suggestions.picks (BZ) + .vi_holdings (VI) both populated with px/bids/offers"
  - item: "Phase B — VI book target-vs-current adds/trims surfaced"
    status: done
    note: "VI-TH/VI-US NAV-vs-bench, holdings, kill streaks, VI-US picks+scores in report; books are EW self-rebalanced by vi-paper-monitor so target=current between runs — ladder rows give the manual-mirror tranches"
  - item: "SET live sync — continuous TNS settlement-alert sync (answered 'build now')"
    status: done
    note: "settrade-email-sync.timer daily 06:45, last run rc=0; tns-estatement-positions --if-new wired into pulse chain"
  - item: "DONE WHEN — refresh job declared in ssot.jobs.yml"
    status: done
    note: "portfolio-pulse entry declared + rendered + timer armed on tony_dell"
  - item: "eToro coverage"
    status: done
    note: "excluded per spec (no account access); disclosed in coverage notes"

lessons:
  - verify_only dispatches still need live-state checks — the 12-24 report gap and the n_held fix were only visible in job-runs.jsonl/journal, not the card comms.
  - portfolio_pulse.py reads experiments/gold-thb-usd-causality/data/* which is gitignored — a bare dispatch worktree needs $DATA_DIR symlinks or SET ladders/hazard render n/a.
  - Script has --out-dir/--no-tg flags — use them for side-effect-free verification; do NOT commit a dispatch-generated portfolio-pulse-<today> report (the 07:15 job owns that path; add/add conflict risk).
  - Retro-dated reports are misleading: the pulse reads current state files, so a --date backfill would stamp today's marks as an old day — leave gaps honest.
