# Dispatch outcome — lab-set-foreign-flow-signal

**Card:** lab-set-foreign-flow-signal · **Branch:** dispatch/20261218-173404-tony-approved-direction-chat-2 · **Commit:** 520d857b884

## What was done

1. **Data audit (card gate, ~45min timebox):** verified `set-foreign-trade.csv` = monthly foreign buy/sell, M฿, 1995-01→2026-11, 383 gap-free obs. Probed set.or.th daily-flow feasibility via playwright+chrome on tony-dell (node playwright in chaba checkout): `GET /api/set/market/{SET,MAI}/investor-type-chart` returns **daily** net buy/sell per investor type but ONLY the trailing ~5 trading days (date-range params ignored; `?period=1Y` gives 13 monthly points; all other periods 400; `?period=5D` = same daily payload). NVDR endpoints latest-day only; site 403s curl (bot protection); Wayback has ~6 scattered snapshots — no historical daily reconstruction possible. **Monthly fallback per card spec**; daily can only accrue forward — collector committed.

2. **Study** (`experiments/fdi-sector-impact/research/flow_study.py`, pre-registered in idea-register.yml `set-foreign-flow` before scoring): flow features net_int/fz12/fz24/mom3; episode-level scoring (first month of contiguous signal runs — kills serial-correlation n-inflation); forward 1m/3m basket excess vs SET; lag0/lag1 (lag1 = publication-lag primary); shifted-flow circular placebo B=500 (card-mandated autocorr preservation) + random-month reference; LONG/FLAT strategies net of 0.70% RT vs SET50 BH + shifted-Sharpe placebo; momentum-regime interaction. 272 cells, Bonferroni α=0.00018.

3. **Data-quality catch:** siamchart closes are unadjusted — 40 member-days |logret|>0.4 are split artifacts (DELTA −2.33 on 2023-04-28 etc.); masked per member-day. Without it, one fake −77% basket-month drove 13/20 naive survivors.

## Result

**Cross-sectional signal survives; no standalone rule survives costs.** 7 Bonferroni survivors, all cyclicals-vs-SET: foreign-buy fz12>+1.5 → tourism +7.2% / estates +4.6% / operations +3.6% mean 3m excess; foreign-sell → petrochem_utilities −4.1..−4.7% (most consistent cell). Index/broad baskets NULL; regime-gate NULL; all strategies ≤ SET50 BH inside own placebo. Verdict: coincident risk-appetite/regime input for sector rotation, not a timer — consistent with the event-lane NULLs.

## Deliverables

- `docs/reports/set-foreign-flow-2026-12-18.md` + `.json`
- `experiments/fdi-sector-impact/research/flow_study.py` (rerun: `.venv/bin/python research/flow_study.py --boot 500 --seed 7`)
- `experiments/fdi-sector-impact/research/fetch_set_investor_type.py` (forward daily collector; needs playwright+chrome host)
- `docs/ssot/idea-register.yml` id=set-foreign-flow, stage=verdict-survives
- `docs/ssot/jobs/lab/2026-12-18-set-foreign-flow-signal.yml` (runbook/decision trail)
- Card comms posted (progress + final). Data outputs in gitignored `experiments/fdi-sector-impact/data/`.

## Verify

`git show 520d857b884`; report has full tables; `data/flow_study.json` has machine-readable verdict (regenerate via flow_study.py).

## Notes for operator

- Daily flow collector is NOT scheduled — needs a host decision (tony-dell gold-lab venv or node playwright); documented in the job yml. Revisit trigger ~18–24mo accrued rows.
- Sibling card `foreign-flow-signal-on-set-do-net-buys-s-b67e07` (OPS-2625) proposes monthly alignment — this study supersedes its data question (monthly confirmed deepest free granularity) but its regime-overlay framing is consistent with the verdict.

lessons:
- set.or.th public API serves investor-type flow only as trailing ~5d daily + monthly aggregates — historical daily does not exist; don't re-probe, use the collector for forward accrual.
- siamchart EOD closes are UNADJUSTED: any study summing daily returns over >~1m windows MUST mask |logret|>0.4 member-days (splits/consolidations) — one DELTA split fake-drove 13/20 naive "survivors".
- For serially-correlated signals, episode-first scoring (first month of each contiguous run) + circular-shift placebo preserves autocorrelation honestly; iid-month placebo overstates significance.
- sector_map electronics and fitout are the IDENTICAL 4-ticker basket, and utilities/petrochem share PTT names — count effective independent baskets, not rows, in multiple-testing families.
- Playwright node module in ~/CascadeProjects/chaba/node_modules + /usr/bin/google-chrome on tony-dell can drive set.or.th's bot-gated API via page.evaluate(fetch) — no python playwright needed.
