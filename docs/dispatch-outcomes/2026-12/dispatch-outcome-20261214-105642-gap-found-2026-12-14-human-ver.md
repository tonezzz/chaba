# Dispatch outcome — vi-verdict calibration loop + watch triggers (OPS-2390)

Card: `vi-verdict-calibration-loop-watch-trigge-50757d`
Branch: `dispatch/20261214-105642-gap-found-2026-12-14-human-ver`
Commit: `7533b58d519` (+ outcome-doc commit)

## What changed

- **`scripts/vi-verdict-report.py`** (new) — scans
  `docs/reports/assessments/*.md` for human verdicts (front-matter
  `verdict:` authoritative, `- Decision:` `[x]` checkbox as fallback +
  mismatch flag), anchors each on `verdict_date:` (fallback assessment
  `date:`), and emits `docs/reports/vi-verdict-report-<date>.{md,json}`:
  - **Calibration**: adjclose return from the first bar on/after the
    verdict date (vi-backtest bar cache `data/vi-backtest/bars/`,
    fetch-on-miss like vi-assess.py) to latest bar + forward +3/+6/+12m
    returns as they mature; per-verdict rollup.
  - **Watch triggers**: latest verdict per sym == `watch` is listed
    with its change-my-mind text and machine-readable triggers —
    `watch_price_below:`/`watch_price_above:` front-matter vs last
    adjclose, and `watch_peers:` + `.BK` tickers extracted from the
    condition text -> each peer's latest scorecard row (newest
    `*vi-score*.json`) + quarterly net-income YoY/TTM trend (Yahoo
    fundamentals-timeseries, cache `data/vi-verdicts/earnings/`,
    ~100d max-age). Advisory only — no auto-buy.
- **`scripts/vi-verdict-commit.sh`** (new) — vi-paper-commit.sh twin;
  pathspec-commits `docs/reports/vi-verdict-report-*` with the
  CHABA_ROLE_COMMIT_OK exec escape + git-safe-push.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — appended
  `vi-verdict-report.py` + `vi-verdict-commit.sh` as ExecStart[2]/[3]
  of existing `vi-paper-refresh` (tony_dell, quarterly). Ordered AFTER
  vi-paper-commit so a verdict failure can't strand paper artifacts;
  note updated.
- **`systemd/generated/tony_dell/vi-paper-refresh.service`** —
  regenerated, diff = exactly the two new ExecStart lines.
- **Assessment front-matter seeded**: SYNTEC.BK `verdict_date:
  2026-12-14` + `watch_peers: [AMATA, CPN, QH, SIRI, WHA, STECON, CK].BK`;
  TOA.BK `verdict_date: 2026-12-13` + `watch_price_below: 14.0`.
- **`docs/reports/vi-verdict-report-2026-12-14.{md,json}`** — first
  calibration snapshot (committed).
- **Runbook**: `docs/ssot/jobs/analysis/2026-12-14-vi-verdict-report.yml`.

## Result / verification

- `python3 scripts/vi-verdict-report.py` in the worktree: 2 verdicts
  parsed, verdict-vs-return table printed (both anchored 2026-12-14,
  ret→date +0.0% — verdicts are ~1 day old, horizons pending as
  designed). Watch section: SYNTEC 4/7 peers improving quarterly NI
  (AMATA +12.1%, SIRI +32.1%, WHA +19.1%, STECON +137.0% YoY vs CPN
  -9.1%, QH -30.9%, CK -25.7%); TOA price trigger "not yet (last
  15.60 vs <=14)". `--no-network` degrades cleanly.
- Synthetic fixtures verified: checkbox-fallback verdicts, `.BK`
  ticker extraction from change-my-mind text, buy/reject handling.
- `render-jobs.py --check`: OK 502 jobs.

## Caveats / follow-ups

- **Install evidence**: card done-when has no auto_done_when install
  checks, but the live `vi-paper-refresh.service` on tony_dell needs
  the jobs-units-converge ansible run (or render-jobs --install) to
  pick up the two new ExecStart lines — next scheduled fire
  2027-02-15 gives ample runway. Not installed from this dispatch
  (no deploy per dispatch rules).
- Quarterly peer earnings use ~5-7 point depth (endpoint cap) so the
  TTM column is usually "—"; YoY is the working signal. Improving =
  latest-4q sum > prior-4q (YoY fallback), sign-safe for losses.
- `verdict_date:`/`watch_*` front-matter fields are human-maintained;
  re-running vi-assess.py on a symbol drops them (re-add after
  re-drafting) — documented in the runbook.
- Peer tickers only auto-extract `.BK` symbols from the
  change-my-mind text; non-BK peers need the `watch_peers:` list.

lessons:
- render-jobs.py --host writes into systemd/generated/<host>/ inside the worktree and regenerates ALL units for that host — most show as untracked noise; keep only the unit your job change touched and delete the rest before committing.
- vi-paper-refresh exec list is a oneshot chain — append new steps LAST so their failure can't strand earlier steps' artifacts; paper-commit before verdict steps is the safe order.
- Yahoo fundamentals-timeseries caps ~7 quarterly points per response even with recent+legacy windows — YoY works, 4q-vs-prior-4q TTM usually doesn't; design trend flags around YoY.
- Assessment front-matter is free-form key: value — optional machine fields (verdict_date, watch_peers, watch_price_below) parse fine alongside generated_by; humans own block 5 so seed trigger metadata there.
