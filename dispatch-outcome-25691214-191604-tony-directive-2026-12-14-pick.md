# Dispatch outcome — vi-us-shadow-book-start-accumulating-us-7dcd7a (OPS-2440)

## What changed

**Workstream 1 — US shadow book (mark-only):**
- `scripts/vi-us-paper.py` (new): weekly refresh/status for a mark-only
  US shadow book. Universe = the 85-name OPS-2425 overlap
  (`vi-us-score.run2_us_symbols()` — committed/reproducible; the
  gitignored `data/vi-us/universe.json` can't be a job input). Scores
  via `vi-us-score.score_one` (EDGAR companyfacts 21d cache + Yahoo
  bars + quoteSummary sector fill + v1 sector overrides: Financials
  neutral legs, REITs excluded, Utilities degraded-FCF). Selection =
  TH gate semantics: score>=60 AND px<=0.77*IV, top-quintile fallback
  when <5 gated; degenerate-flagged names ineligible on BOTH paths.
  Equal-weight USD NAV marked on Yahoo **adjclose** (total return,
  dividends included — candle-backtest's unadjusted close is only
  used inside the scorer's price leg, same as OPS-2425). Benchmark =
  equal-weight mean of all 85 scored names. No cash, no costs, NO
  promotion path; US names never touch the TH book.
- `docs/reports/vi-us-paper-ledger.json` — seeded by a full in-session
  85-name refresh: rule=top-quintile (only CMCSA + T gate-eligible
  after flags <5), 14 picks, NAV $100,000 baseline.
  `docs/reports/vi-us-paper-2026-12-14.{json,md}` first report.
- `scripts/vi-us-paper-commit.sh` (new): vi-paper-commit.sh twin,
  pathspec `docs/reports/vi-us-paper-*`, exec-role escape +
  git-safe-push.
- `ssot.jobs.yml`: `vi-us-paper-refresh` — Sun 06:30 Asia/Bangkok on
  tony_dell exec checkout, 60m timeout, condition_path-guarded,
  emit_run, persistent. Units rendered under
  `systemd/generated/tony_dell/vi-us-paper-refresh.{service,timer}`.
  **Install still pending** — dispatch close-out doesn't install;
  goes through ansible jobs-units-converge post-merge (noted in the
  job note + runbook).

**Workstream 2 — degenerate-score flags:**
- `scripts/vi-us-score.py`: `degenerate_reasons()` — pre-registered
  thresholds iv/px outside [0.1,5], |ROE|>100%, div_yield>15%. Flags
  land in score JSON (`degenerate`, `gate_eligible=false`,
  `degenerate_note`) + a 'Degenerate-score flags' MD section +
  `n_degenerate` payload count. Scores unchanged — flags warn only.
  US pipeline only; `vi-score.py` TH path untouched.
- Flag pass over the 85-name set: **16 flagged** — BKNG
  (iv/px=14.6 + div_yld=24.6%, the pilot nonsense case), 9 names
  iv/px<0.1 (AMD AVGO LLY MDT PANW PLTR SHOP TSLA), 7 names |ROE|>100%
  (AAPL HD MA MCD ORLY PM ABBV — mostly legit buyback compounders,
  flagged conservatively per spec). Report:
  `docs/reports/vi-us-degenerate-flags-2026-12-14.md`.

## Result / verification

- `vi-us-paper.py refresh --limit 5` smoke (env-pinned /tmp paths)
  verified end-to-end before the full run; full 85-name refresh
  completed in-session and seeded the committed ledger.
- Scores match OPS-2425 (AAPL 70.3, ACN 77.0, CMCSA 82.3, BKNG 69.6).
- `render-jobs.py --check`: OK 492 jobs; `--host tony_dell` rendered
  the new units (also swept pre-existing manifest/generated drift for
  set-factor-paper + portfolio-morning-advice — committed since the
  renderer output reflects already-committed manifest entries).
- Pre-commit SSOT validation passed.
- Commit `bdb189eb63b` on `dispatch/25691214-191604-tony-directive-2026-12-14-pick`
  (15 files). NOT pushed per dispatch rules — merge-sweep lands it,
  then chaba-repo-sync delivers the script to the exec checkout and
  jobs-units-converge installs the timer.
- Runbook: `docs/ssot/jobs/trading/2026-12-14-vi-us-shadow-book.yml`.

## Notes for reviewer

- Job-card done-when: units are declared+rendered+committed but NOT
  installed (no deploy in dispatch). First real timer fire happens
  post-merge+converge; `condition_path` makes the unit skip cleanly
  until the script lands.
- ROE>100% flags some high-quality names (AAPL/HD/MA) — conservative
  by spec; flagged in the report as a possible threshold revisit.

lessons:
- Yahoo chart API 429s hard on this host: parallel fetches (2-6
  workers) AND a browser UA on query1 both tripped it; serial fetch +
  query2 + plain `chaba-*` UA + 4s*(n+1) backoff works reliably.
- candle-backtest `fetch_bars` returns unadjusted close `Bar` tuples,
  NOT the `{bars: [[t,...,adjclose]]}` record shape vi-paper.py uses —
  don't reuse its helpers for total-return marking; fetch adjclose
  directly from the chart API (`indicators.adjclose[0].adjclose`).
- `render-jobs.py --host <h>` rewrites the whole host dir — it will
  surface pre-existing manifest/generated drift (set-factor-paper,
  portfolio-morning-advice this run); commit the re-render or revert
  deliberately, don't leave it ambiguous.
- vi-us-score `score_one` is importlib-reusable for batch pipelines —
  pass a Namespace(refresh, asof, no_yahoo, include_reits, scorer).
