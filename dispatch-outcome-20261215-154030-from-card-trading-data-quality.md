# Dispatch outcome — trading-corporate-action-total-return

Card: `trading-corporate-action-total-return` (spec from
`docs/reports/trading-strategy-eval/data-quality-execution-realism.md`
§4.2–4.3). Host: mn01 worktree; heavy lifting on tony-dell (lab data
dir + venv + playwright cache live there only).

## What changed

**New scripts**
- `experiments/gold-thb-usd-causality/live/fetch_yahoo_events.py` —
  Yahoo `events=div,splits` harvester → `data/set_yahoo_events/<T>.json`
  (stdlib only). Ran for all 290 PIT-universe tickers on tony-dell:
  230 ok / 2 empty / 60 permanent 404s (delisted/renamed — verified
  by direct probe + slower retry pass).
- `experiments/gold-thb-usd-causality/live/fetch_set_corporate_actions.py`
  — SET factsheet API (`stock_corpaction` + `stock_divhist` XD) for an
  arbitrary ticker list via the `fetch_set_bulk.py` Incapsula path.
  Ran for the 239 non-SET50 tickers → `data/set50_factsheets/api/`
  now holds 291 ticker dirs.
- `experiments/trading-strategy-eval/build_corporate_action_dataset.py`
  — merges both sources into normalized JSONL (SET wins, Yahoo
  corroborates ±10d/~2%, unmatched Yahoo kept deep-history).
- `experiments/trading-strategy-eval/build_total_return.py` — writes
  `<panel>_tr/<T>.csv` adding backward-adjusted `tr_close`
  (cash/stock-div/rights factors; segment breaks at >60 bench-row
  gaps or detector dates — THAI basis break never crosses).
- `experiments/trading-strategy-eval/detect_series_breaks.py` —
  gap/tail/jump classifier → `unmarkable_dates` feed.
- `experiments/trading-strategy-eval/tr_sensitivity.py` — 2×2×2
  raw/raw+breaks/TR/TR+breaks driver.

**Modified**
- `score_wave1.py`: `load_stock_panel` gained `price_mode` +
  `series_breaks` (returns dir_sub as 5th value);
  `evaluate_basket` + `main` gained `--price-mode {raw,total-return}`
  and `--series-breaks`; TR metrics carry `price_mode` /
  `price_panel_dir` markers and scorecard notes disclose benchmark
  stays price-return.
- `score_wave1_pit.py`: same two flags.
- `respec_liqgate_momentum.py`, `score_god_pit_liq.py`,
  `scrub_god_pit_liq.py`, `shadow_alerts.py`: unpack-5 compat.

**Committed artifacts**
- `experiments/trading-strategy-eval/corporate-actions-v1.jsonl` —
  7,529 events, 244/290 symbols (v1, versioned).
- `docs/reports/trading-strategy-eval/total-return-2026-12-15.md` +
  `total-return-2026-12-15/` — report + series-breaks.json,
  ca-coverage.json, total-return-build.json, tr-sensitivity.json,
  pit-scorecard-{tr,rawbreaks}/, wave1-scorecard-tr/.
- `docs/ssot/jobs/experiments/2026-12-15-trading-corporate-action-total-return.yml`.

## Result

- CA dataset: 7,529 events (5,590 cash div, 251 stock div, 42 rights,
  48 warrant, 16 subsidiary-rights, 1,582 meetings); xdates 1990→2027.
- TR panels built for all 3 stock panels on tony-dell data dir
  (gitignored; rebuildable). Verified numerically: CPALL XD-2026
  TR −0.77% vs raw −4.40%; COM7 XD(ST)-2022 raw −49.4% → TR +2.4%;
  THAI break segments isolated.
- Detector: THAI 2021-05-17→2025-08-04 = series_break (1,021
  unmarkable dates); THAI 2021-04-16 −41% reopen = short_gap
  (tradable halt, correctly NOT masked). 30 series_breaks in
  set_pit_stocks.
- Scorer: TR flag exercised end-to-end. PIT TR run: neglect-liquidity
  set100 −22.9%→+25.7% total, set50 −1.2%→+47.5% (~+4.5%/yr dividend
  accrual on strategy leg); benchmark stays price-return → excess
  overstated, needs index TRI for fair comparison. Break mask
  verified firing but score-neutral today (no held position spans a
  break — prospective guard).
- Coverage gaps documented: 51 set_pit names with zero CA events
  (delisted/renamed, both sources 404); XB benefit value not modeled.

## How to verify

- `python3 -m py_compile` clean on all touched files; full pipeline
  re-run end-to-end on tony-dell with final harvest.
- Spot-check: `grep '"ticker": "COM7"' corporate-actions-v1.jsonl`
  → XD(ST) 2022-03-11 share_mult=2.0 source=set_api+yahoo;
  `THREL` "61:1" → 1.0164.
- Re-run commands in the report's Reproduce section.

lessons:
- SET factsheet `ratio: "A : B"` means A OLD shares entitled to B NEW (new_per_old = B/A) — the inverse of the intuitive reading; always verify against prices before trusting ratio fields.
- Yahoo .BK 404s are persistent for delisted/renamed Thai names (BIGC, DTAC, LHBANK) — a slow retry pass distinguishes throttling from genuine absence; don't assume rate-limit.
- tony-dell lab `.venv` lives at `experiments/gold-thb-usd-causality/.venv`, NOT the repo-root `.venv` — check `ls` before hardcoding paths in remote commands.
- `score_wave1.load_stock_panel` callers are scattered (shadow_alerts, score_god_pit_liq, scrub, respec) — changing its return arity breaks 4 files; grep for callers before signature changes.
- Registry `wave_1` now only contains mai-dual-momentum (+paper_summary sector-mom12); basket strategies are status=retire so score_wave1.py never exercises stock panels — the live basket path is score_wave1_pit.py + tr_sensitivity.py.
