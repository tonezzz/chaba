# Dispatch outcome — dead-cat-gainer-reversion-v2 (OPS-2638)

## What was done

Ran the pre-registered KILL-OR-PROMOTE realism tests for the SET
daily-gainer dead-cat LS (follow-up to OPS-2601). New script
`experiments/gold-thb-usd-causality/research/set_daily_gainer_v2.py`
reuses the v1 loaders/conditioners and adds: SET100-PIT + broker-SBL
borrow masks, three entry-timing variants (signal close / next-open
naive / zero-plus-compliant open), the SET uptick/zero-plus price
rules, first-hour VWAP from `set_intraday` 5m bars, and a pooled
≥+3% & volume>2×med20 basket LS sim. PIT data was rsynced from
tony-dell into the worktree's gitignored `data/` dir.

## Result: REJECT (both kill criteria failed)

- **Borrow coverage**: dead-cat events (mom6≤0 gainers, up-regime)
  are SET100-PIT members only 46.8% (≥+3%) / 38.6% (≥+5%) of the time;
  Bualuang SBL snapshot 2026-12-04 similar (~46%/39%); SET100∩SBL
  ~35%/27.5%. Below the 50% promote bar; e5 below the 30%
  dead-on-arrival line on the strict intersection.
- **Entry timing**: naive next-open entry is net-NEGATIVE (edge is an
  overnight-gap artifact); zero-plus-compliant open entry beats
  close-entry on price but ~6–8% of gap-down shorts go unfilled.
- **Uptick rule**: costs only ~2–9bp (flag rates 0–6%) — not the killer.
- **Pooled basket**: volume filter is a strict subset of ≥+3% — it
  thins baskets (1.09 vs 1.93 mean short names) and degrades the edge
  (net Sharpe −0.17 vs +1.75).
- **Tradeable sim** (borrow-masked, zp-open, uptick pen): net Sharpe
  −0.10 / +0.33 / −0.87 for e3/e5/pooled — all <1.0. v1 close-entry
  numbers reproduced exactly (1.75/2.97) as a sanity check.

## Deliverables (committed on dispatch branch)

- `docs/reports/set-daily-gainer-v2-2026-12-18.md` + `.json`
- `experiments/trading-strategy-eval/strategy-registry.json` —
  `set-daily-gainer-ls` status `candidate` → `reject` with v2 evidence
- `experiments/gold-thb-usd-causality/research/set_daily_gainer_v2.py`
- `experiments/gold-thb-usd-causality/research/set_sbl_bualuang_2026-12-04.txt`
  (Bualuang SBL token list; TTB Wealth site was HTTP 503, SET list
  needs login — noted as proxy in report)

## How to verify

```
cd experiments/gold-thb-usd-causality
python3 research/set_daily_gainer_v2.py --from 2007-01-01 \
    --out ../../docs/reports   # needs gitignored data/ from tony-dell
```

Registry entry `set-daily-gainer-ls` now carries `status: reject` +
`v2_report`/`v2_json`/`v2_finding` evidence pointers.

lessons:
- Thai zero-plus tick INVERTS naive vs compliant short-entry P&L on gap-downs: compliant fills at prior close are *better* for shorts; naive open-entry understates the short leg — model entry price, not just timing.
- SET short-eligibility for common stocks = SET100 PIT membership (set_constituents_pit.csv is already PIT); broker SBL lists (e.g. Bualuang PDF) are current snapshots only — fine as upper bound, never PIT.
- Event-study "thicken the basket" filters can backfire: vol>2×med20 was a strict subset of ≥+3% and selected informed-flow gainers that don't revert (net Sharpe +1.75 → −0.17).
- ttbwealth.co.th returns HTTP 503 to non-browser fetches; Bualuang publishes its SBL allowable list as a public PDF — usable broker-borrow proxy.
- set_intraday 5m bars only cover ~1 month (2026-11-16→12-17, ~106 syms) — intraday entry studies are window-limited; check _manifest.json coverage before promising VWAP tests.
