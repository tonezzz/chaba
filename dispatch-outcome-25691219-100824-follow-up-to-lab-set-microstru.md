# Dispatch outcome — lab-lowvol-paper-promotion (OPS-1743)

**Result: DONE — decision gate evaluated NOT MET; forward paper live.**

## What changed (commit fbdb119bd56 on dispatch branch)

- `docs/reports/lowvol-promotion-2026-12-19.md` — implementability
  report answering legs 1–4 with numbers + gate verdict.
- `docs/reports/lowvol-promotion-2026-12-19/` — artifacts:
  `implementability_summary.json`, `pick_stats.csv` (11.9k
  rebalance×pick rows), `concentration_curve.csv`,
  `cost_sensitivity.csv`.
- `experiments/fdi-sector-impact/research/lowvol_implementability.py` —
  Leg A analyzer; imports `microstructure_factor_study.py` verbatim.
- `experiments/gold-thb-usd-causality/live/set_lowvol_paper.py` — Leg B
  forward paper script (same verbatim import + `true_month_ends()` so
  the open month can't trigger daily rebalances).
- `docs/ssot/infrastructure/ssot.jobs.yml` — new `set-lowvol-paper`
  job (tony_dell, daily 08:10, condition_path pre-merge pattern) +
  rendered `systemd/generated/tony_dell/set-lowvol-paper.{service,timer}`.
- `docs/ssot/idea-register.yml` — `set-lowvol-anomaly` entry (stage
  `ledger`) with the verbatim pre-registered decision gate + per-clause
  verdicts; `experiment_counts.set-lowvol` = 21 cells.

## Findings (Leg A)

- Baseline reproduces exactly (+702.74pp). Cost: survives **1.5% RT**
  (+253.6pp; 1.0% RT +510.8pp) — gate (a) PASS, though E2 era thins
  to +2.3pp at stressed cost.
- Basket = ~41 names/rebalance (24–49), 242 distinct names; median pick
  turnover 8.6M THB/day, p10 0.36M, stale tail exists (TWZ pvol=0.0 in
  the current book). 28% SET50 / 41% SET100 members; sector-diversified;
  market cap not computable (no shares column — stated honestly).
- Concentration: **top-20 retains only 32.1%** of quintile excess —
  gate (b) FAIL. Curve is non-monotone: top5 = −284.8pp (frozen-name
  adverse selection); ~30 names needed for >50%, top50 = 146%.
- Vehicle: **no SET low-vol ETF exists** (verified — SET's low-vol is a
  research theme, not a product). Direct ~40-name basket is the only
  expression.
- Capacity: no bind at ~1M THB book scale (6.8% participation at p10
  pick); binds ~single-digit-M THB via thin tail. Floored variants are
  thinner than they look (~15/~10 names avg) — flagged for a floored
  concentration check if ever revisited.

## Leg B — live

- Three ledgers seeded in `~/set-eval/paper/`:
  `ledger_{oos,oos-liq50m,oos-liq100m}_lowvolq.csv` + summaries.
  Entry = 2026-11-30 month-end, picks verified **identical** to the
  backtest's last rebalance (46/46 names); marking forward from
  2026-12-01. First 12 sessions: unfloored +0.21% vs bench −2.39%
  (+2.6pp) — accumulation start, gate (c) reads at 3–6 months.
- Job `set-lowvol-paper` declared + `render-jobs.py --install` run:
  timer active, next fire 2026-12-20 08:12; service gated by
  `condition_path` until merge → chaba-repo-sync lands the script
  (documented pre-merge pattern; manual seed run rc=0 is the first-run
  evidence).

## Verify

- Report: `docs/reports/lowvol-promotion-2026-12-19.md`
- Ledgers: `ls ~/set-eval/paper/*lowvolq*`; timer:
  `systemctl --user list-timers set-lowvol-paper.timer`
- Gate: `docs/ssot/idea-register.yml` → `set-lowvol-anomaly.promotion_gate`

## Notes / follow-ups (carded in register, not new cards)

- Floored-variant concentration check is the honest next step IF the
  idea ever advances (floored quintiles are ~10–15 names).
- vol×size double-sort (parent report's own recommendation) remains
  open — this pass showed the extreme low-vol tail is adversely
  selected, which a double-sort would quantify.

lessons:
- `month_end_dates()`/`resample("ME").last()` treats the still-open month's last bar as a rebalance — fine for finished backtests, daily-churn bug for forward jobs; gate candidates on "a later cal day exists".
- The study's 200-char `holdings` truncation silently drops names in ~46-name baskets (looked like pick mismatches — it was "SIS" = truncated "SISB"); store full lists for wide baskets.
- Fixed-topK concentration is a different question than frac-of-eligible: quintile n varies 24–58 with eligible count, so fixed-50 can beat "quintile" — compare like-for-like when reading concentration curves.
- `condition_path` + render-jobs --install on the job host is the clean pre-merge pattern: timer active immediately, service skips until the script lands via chaba-repo-sync.
