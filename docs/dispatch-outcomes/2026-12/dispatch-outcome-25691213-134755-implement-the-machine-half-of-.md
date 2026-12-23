# Dispatch outcome — vi-forensic-flags-auto-red-flag-scorecar-07ea70 (attempt 2)

## What happened

Attempt 1 (tony-macbook, 13:23–13:39) actually **completed the full build and
first run** — it posted a DONE comms with results — but the provider session
died on a rate-limit exit before the runner could commit. Merge-sweep found
3 uncommitted files in `dispatch-wt-20261213-132341-*` on tony-macbook and the
retry was queued. No remote branch was ever pushed.

Attempt 2 (this session, tony-dell) recovered the work product directly:

- `ssh tony-macbook` + `scp` pulled the 4 deliverable files out of the dead
  attempt's worktree into this worktree (read-only recovery; nothing on
  tony-macbook was modified).
- Reviewed `scripts/vi-flags.py` (1131 lines, stdlib, reuses
  `vi-backtest.py` timeseries/bars fetchers + `vi-score.py` siamchart
  universe), the generated report, and the SSOT job trail.
- Re-verified live: ran `vi-flags.py --symbols BANPU.BK,RCL.BK,SPALI.BK
  --no-bars` — fresh Yahoo fetch reproduced the committed report exactly
  (BANPU 4 flags incl. fcf_conversion 0.23 / div_coverage 0.33 /
  leverage 2.6x / earn_vol 3.3x; RCL div_coverage -0.96 + earn_vol 16.4x;
  SPALI fcf 0.23 + wc_drift + div_coverage -0.04).
- Confirmed ledger overlay is current: `docs/reports/vi-paper-ledger.json`
  still holds the same 6 positions dated 2026-12-13.
- Committed `b47cbb69c1c` on `dispatch/25691213-134755-implement-the-machine-half-of-`;
  pre-commit SSOT validation + ssot-optimize gate passed.
- Posted final comms to the card.

## Deliverables (commit b47cbb69c1c)

- `scripts/vi-flags.py` — 7 forensic flags per name: accruals_gap,
  fcf_conversion, wc_drift, capex_trajectory (info), div_coverage,
  leverage_trend, earnings_volatility. ADDITIVE ONLY — vi-score.py scoring
  and vi-paper.py selection untouched.
- `docs/reports/vi-flags-2026-12-13.{md,json}` — 80-name TH universe:
  58 flagged (26 high / 32 medium worst-severity), 2 no-data (DIF.BK,
  THCOM.BK). Ledger overlay: RCL.BK + SPALI.BK HIGH; AEONTS wc_drift;
  SIRI/TOP earn_vol med; BBL clean.
- `docs/ssot/jobs/trading/2026-12-13-vi-forensic-flags.yml` — full trail:
  data findings (shallow ~5y annual / ~7q quarterly store, windows filter
  not page, sign conventions, bank data gaps), alternatives evaluated,
  caveats, verify commands.

## Result

Card spec satisfied: machine half built, full-universe report generated,
ledger overlay included, human-layer checklist documented in the report
header. Flag-vs-outcome correlation stays deferred per spec (>=2 quarterly
refreshes, then a separate card decides gating).

## How to verify

```
python3 scripts/vi-flags.py --symbols BANPU.BK,RCL.BK,SPALI.BK --no-bars \
    --out-prefix vi-flags-check
# expect: BANPU 4 flags, RCL 2 (div_cov+vol, high), SPALI 3 (fcf+wc+div)
```

Report: `docs/reports/vi-flags-2026-12-13.md` — flagged-names table,
per-flag detail, ledger overlay table, clean/no-data lists, caveats.

lessons:
- Dispatch sessions can die AFTER posting DONE comms but BEFORE the runner commits — always check `git branch -r`/worktree state before rebuilding; ssh-recovery of the dead attempt's worktree files is faster than reimplementation.
- tony-macbook dispatch worktrees under `~/CascadeProjects/dispatch-wt-*` persist after the session dies — recoverable via BatchMode ssh + scp.
- `ssot-optimize-gate` and SSOT validation run in pre-commit even on dispatch branches — new `docs/ssot/jobs/**.yml` files must pass full validation (this one did).
- fundamentals-timeseries store is shallow (~5 annual FYs, ~7 quarters); period params filter, never page — documented in the job trail for future VI work.
