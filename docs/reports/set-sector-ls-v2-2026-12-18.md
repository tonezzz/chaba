# SET sector LS v2 — cover-on-demotion, real borrow cost, execution rules — 2026-12-18

Card: `sector-ls-v2-cover-on-demotion-rule-real-0fca7f` (OPS-2621).
Follow-up to OPS-2602 (`set-sector-ls-2026-12-15.md`), OPS-2618
(`set-ls-expression-feasibility-2026-12-15.md`) and the same-day
`set-short-leg-feasibility-2026-12-18.md` memo (SBL via TTB Wealth
confirmed; stock-borrow basket is the chosen expression).

Machine-readable artifact: `set-sector-ls-v2-2026-12-18.json`;
per-variant monthly ledgers `ls-v2-<variant>.csv` (same directory);
seed paper ledger + coverage files in `set-sector-ls-v2-ledger/`.
Eval code: `experiments/gold-thb-usd-causality/research/set_sector_ls_v2.py`;
paper ledger: `experiments/gold-thb-usd-causality/live/set_sector_ls_paper.py`.

## Verdict (up front)

**v2 confirms the LS structure is rule-complete and still beats the
benchmarks — but the v1 Sharpe advantage over long-only does NOT
survive execution-realistic modeling.** Under stock-level baskets,
cover-on-demotion, real SBL borrow (3.5%/yr + roll spread) and the
XD/XR/XW entry rule, gated fine-sector mom12 LS returns **+205.3%
total, CAGR 5.78%, Sharpe 0.53, maxDD −28.3%** (2007-01 → 2026-12,
n=239 months, 137 invested) vs the live LO gated ledger +358.7%,
Sharpe 0.55, maxDD −44.1%, and SET buy-hold +112.6%.

Honest read: **Sharpe is now a wash vs long-only (0.53 vs 0.55)** —
v1's 0.75 was partly a group-level modeling artifact. What survives:
~16pp smaller max drawdown, positive spread in up regimes only (the
gate is still the whole edge), and a short leg that is now *proven
rule-compliant end-to-end*. The remaining LS-vs-LO question is an
empirical one — which is exactly what the new forward paper ledger
exists to answer. **Registry: keep `sector-mom12-ls` at candidate**,
now with a live mark-only ledger; do not promote on in-sample numbers.

## What changed vs v1

v1 (`set_sector_ls.py`) modeled the book at GROUP level — each
bottom-tercile sector contributed its EW member return — with flat
per-turnover costs and static eligibility. v2 (`set_sector_ls_v2.py`)
rebuilds both legs at single-name level and adds:

1. **Cover-on-demotion** — shorted names are restricted to SET100-PIT
   members; a name whose SET100 membership ends mid-hold is
   force-covered at the first trading day after `valid_to` and earns
   short P&L only until cover. (PIT rows are per-review-period —
   contiguous intervals are NOT demotions; the sim scans trading days
   for the first genuine non-member day. An earlier naive
   valid_to-boundary reading produced 827 false covers; the correct
   count is **73**.)
2. **Real borrow cost** — 3.5%/yr on outstanding short notional,
   calendar-day accrued per name until exit/cover (≈0.29%/month on a
   full short book), plus 10bp per-roll short-side spread on |Δw|.
   15% WHT applies to the *lender* side of the SBL fee — borrower
   quotes are gross, noted not modeled. On-call recall cannot be
   modeled — **operational risk**, flagged.
3. **Execution rules** — no short entry when an XD/XR/XW/XB/SPLIT
   ex-date (corporate-actions-v1.jsonl) falls inside the intended
   hold month; group weight renormalizes over remaining names.
   Uptick rule (strictly-above-last fill the day after a ≥10% down
   close) flagged per holding. ATO/ATC avoided by the month-end-close
   rebalance convention — noted, not modeled.

## Results — gated fine-sector mom12 LS, 2007-01 → 2026-12

| variant | ann% | t | total% | CAGR% | Sharpe(mo) | maxDD% | borrow/mo% | short not | covers/mo | cover drag% | CA excl | uptick |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| stock_sym15 (demote on, 15bp both legs) | 8.05 | 2.99 | 330.0 | 7.61 | 0.67 | −23.5 | — | 1.00 | 0.53 | −7.89 | 141 | 0 |
| v1replica (no demote, 15/45bp flat) | 7.27 | 2.64 | 266.4 | 6.75 | 0.59 | −30.6 | — | 1.00 | 0 | 0 | 0 | 0 |
| **v2_realborrow (PRIMARY)** | **6.31** | **2.36** | **205.3** | **5.78** | **0.53** | **−28.3** | **0.164** | 1.00 | 0.53 | −7.89 | 141 | 0 |
| v2_nodemote (real borrow, no cover rule) | 5.88 | 2.17 | 179.1 | 5.30 | 0.49 | −26.6 | 0.167 | 1.00 | 0 | 0 | 141 | 0 |
| v2_noca (real borrow, no CA rule) | 6.88 | 2.55 | 241.3 | 6.37 | 0.57 | −32.1 | 0.164 | 1.00 | 0.54 | −4.01 | 0 | 0 |
| v2_borrow2x (7%/yr stress) | 4.35 | 1.63 | 106.9 | 3.73 | 0.37 | −33.9 | 0.328 | 1.00 | 0.53 | −7.89 | 141 | 0 |

Reference (v1 group-level, 2007→2026-11): gated sym15 +405.8% /
Sharpe 0.75 / maxDD −25.8%; gated asym 15/45 +305.5% / 0.65 / −29.2%.
Live LO gated ledger: +358.7% / 0.55 / −44.1%. SET buy-hold +112.6%;
EW-all-PIT +48.8%.

## Reading the deltas

- **Cover-on-demotion is real but cheap.** 73 forced covers over 137
  invested months (24 months affected, ~0.5/invested-month; clusters
  after semi-annual reviews — see `cover_events_by_year` in the JSON).
  Total cover drag **−7.89%** — negative, i.e. covering *helped*: names
  demoted from SET100 tended to rebound, so forced covers avoided
  post-demotion short losses. The rule is mandatory in practice and
  costs nothing measurable here; borrow-refusal substitution within
  the same bottom-tercile sector remains the operational answer for
  names that can't be borrowed at all.
- **Real borrow is slightly WORSE than v1's flat assumption — the
  "expect slight improvement" call was wrong, and here's why.** v1
  charged 0.45% × short *turnover* (~0.33/month → ~0.15%/month
  effective). Reality charges ~0.29%/month on *standing notional*
  (borrow fee doesn't care that the book turns over slowly) + ~0.04%
  roll → ~0.20%/month effective. Real-borrow v2 (205%) vs stock-level
  v1-replica (266%) ≈ −61pp total; vs sym15 stock-level (330%) the
  whole realistic cost stack ≈ −125pp. Borrow fee is the dominant
  sensitivity: at 7%/yr the book still compounds (+107%, Sharpe 0.37)
  but the margin is thin.
- **XD/XR/XW entry exclusion costs ~36pp total** (241% → 205%) — 141
  name-entries skipped over 19 years. It's a SET rule, not optional;
  the renormalization keeps the group weight intact.
- **Uptick rule never bound.** Across 3,708 short name-months the
  worst prior-day close-to-close return was **−7.96%** — zero ≥10%
  down closes. Thai large caps in the borrowable universe essentially
  never trigger it; non-issue for this basket (unlike the
  daily-gainer cohort, OPS-2638).
- **Stock-level vs group-level costs ~40pp/0.06 Sharpe itself**
  (v1replica 266%/0.59 vs v1 group asym 305%/0.65) — membership and
  exit timing at name level is stricter (last-live-price exits capture
  delisting declines the group EW masked).

## Paper ledger (forward OOS)

`live/set_sector_ls_paper.py` emits a mark-only monthly ledger with
the identical engine (`--tag sector-mom12-ls --regime6m`, files
`ledger_ls_sector-mom12-ls_mom12_regime6m_lsv2.csv` +
`summary_ls_*.json` + `covers_ls_*.json`). Seed run committed at
`docs/reports/set-sector-ls-v2-ledger/` (239 rows, 2007-01→2026-12,
matching v2_realborrow). **Wiring pending:** add the two ledger
commands (full + `--from 2026-12-14` oos tag) to the `set-sector-paper`
job exec in `ssot.jobs.yml` and run `render-jobs.py --host tony_dell
--install` — left as a follow-up because unit install is a deploy
step outside this dispatch.

## Caveats

1. Current-snapshot sector classification (same bound as v1);
   ~43 delisted UNKNOWNs excluded; raw unadjusted closes.
2. Borrow *inventory* is not modeled — eligibility ≠ availability;
   ~30% of short notional lacked a Bualuang SBL quote in the
   feasibility snapshot (same-sector substitution assumed).
3. SBL on-call recall, ATO/ATC auction rules, and intraday execution
   are unmodeled — operational, not research, risks.
4. regime6m gate carries the parent eval's in-sample selection;
   forward OOS via the new ledger is the arbiter.
5. Multiple-testing caveat stands; the pattern (up-regime positive /
   down-regime negative) is the evidence, not any cell.

## Registry recommendation

Keep `sector-mom12-ls` at **candidate** — update `exact_rules`,
`evidence`, `execution_notes` (done in this commit). The case for
promotion to paper-ledger status is now *forward evidence*, not
in-sample: v2 shows the structure survives every rule we can encode,
still beats SET/EW, halves the LO drawdown, but no longer beats LO on
Sharpe. If the forward ledger shows the up-regime spread persisting
through 2027, revisit adoption; the borrow2x stress (Sharpe 0.37) is
the number to watch if SBL fees drift up under the Jan-2027 tightening.

## Reproduce

```
# worktree/exec checkout with lab data staged (rsync data/ from
# tony-dell ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/)
cd experiments/gold-thb-usd-causality
python3 research/set_sector_ls_v2.py --from 2007-01-01 --out ../../docs/reports
python3 live/set_sector_ls_paper.py --from 2007-01-01 --tag sector-mom12-ls --regime6m \
    --out ../../docs/reports/set-sector-ls-v2-ledger
# needs: set.csv, set_constituents_pit.csv, set_pit_sectors.csv,
#        set_pit_stocks/*.csv, ../trading-strategy-eval/corporate-actions-v1.jsonl
```
