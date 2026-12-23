# Data Quality & Execution Realism — Wave-1 basket evidence layer

Card: `trading-data-quality-execution-realism` · Date: 2026-12-14
Scope: audit missing/unexpected closes in the basket-position evidence
layer, make the missing-close policy explicit, re-score affected
artifacts, and card (not silently fix) execution-realism gaps.
Machine-readable companion: `data-quality-execution-realism.json`.
Reproduce: `audit_missing_closes.py` (see §6).

## TL;DR

- The legacy scorer silently erased halt/suspension gap moves:
  `reindex(cal, method="ffill")` on the union-indexed price frame
  exact-matched nearly every benchmark day, so ticker-absent days came
  back NaN and NaN returns were zero-filled. **13 trading days** carried
  economically meaningful resumption moves; the largest is THAI's
  2021-04-16 post-halt reopen at −41% on a ~10% weight (**−4.12pp**
  portfolio delta in one day).
- v3 policy (schema `basket-position-ledger/v3`): scorer carries the
  last close forward ≤60 benchmark rows (~3 months); longer silences are
  unmarkable series breaks; carried marks (`is_ffilled=1`) are never
  Oracle entry/exit candidates; lots with no markable entry are excluded
  and counted (`position_lots_skipped_unmarkable_entry`).
- Headline impact on the only affected scored strategy
  (neglect-liquidity, SET100): total return **+650.5% → +586.9%**
  (−63.6pp), Sharpe 1.11 → 1.06. All divergence accrues by end-2022;
  post-2022 ledgers are identical. MAI dual-momentum and
  sector-mom12 are bit-identical. The strategy was already `retire`
  (PIT collapse, Tony decision 2026-12-14) — this change does not alter
  any registry status.
- Oracle impact is small and directionally honest: hindsight capture
  median 24.0% → 23.2%, constrained capture median 86.6% → 85.0%;
  v3 eliminates the one observed stale-mark Oracle fill (THAI
  constrained exit 2021-05-24, a price that never traded).
- Execution-realism gaps confirmed and carded: no liquidity/
  participation constraint on a strategy that *selects* the least
  liquid names (pick median turnover 19.8M THB/day, p10 5.8M), flat
  0.15% cost, unadjusted prices (no dividends/total-return, no
  corporate-action adjustment — THAI's +216% delist→relist basis break
  is the concrete case), and a silent feed-death mode (THCOM series
  ends 2026-09-25).

## 1. Missing-close audit

Reproduce with `experiments/trading-strategy-eval/audit_missing_closes.py`
(full JSON: `data-quality-audit-missing-closes.json`).

### Source panels (`data/set100_stocks`, `data/set50_stocks`)

| panel | tickers | missing close rows | nonpositive close | benchmark days absent |
|---|---|---|---|---|
| set100_stocks | 100 | 0 | 0 | 1,981 |
| set50_stocks | 51 | 0 | 0 | 2,121 |

Source CSVs contain **no NaN/blank closes** — every gap is an *absent
row* (halt, suspension, delisting, feed death). "Benchmark days absent"
counts trading days where the ticker has no row inside its own
first→last span; concentrated in known cases:

- **THAI** — COVID halt 2021-02-25→04-15 (51d), then delisted/suspended
  2021-05-17→2025-08-04 (~4 years, relisted at 10.50 vs 3.32 last
  print — a share-basis break, see §4).
- **THCOM** — feed ends 2026-09-25, ~52 trading days before panel end
  (2026-12-11); no halt marker, looks like a source-data death.
- Shorter gaps: JTS (16 days), BANPU (10), GULF (9), TRUE (9), TIDLOR
  (7), SCB (6), AEONTS (4), plus singles (EA, PLANB, VGI, WHA).

### Committed path artifact (v3, post-fix)

`basket-position-paths.csv`: 54,046 rows; `is_ffilled=1` on 164 rows
(144 set100 + 20 set50) across 34 lots; `close_used` blank on 11 rows —
all inside one lot (`…-l00434`, THAI 2021-06-30→08-31) on days beyond
the 60-row carry limit. `close_oracle` is never blank (unbounded
in-lot fill for endpoint marking; staleness exposed via `is_ffilled`).

Pre-fix (v2 committed artifact, from git history): 52 path rows with
blank `close_used` across 11 lots; `n_missing_close_days>0` on 31 lots
/ 22 episodes; `close_oracle` silently ffilled *all* internal gaps,
including days that could never have traded.

## 2. Missing-close policy (explicit, v3)

Defined in `basket-position-schema.json → missing_close_policy`:

| case | scorer (`close_used` / ledger) | Oracle (`close_oracle` / fills) |
|---|---|---|
| ticker absent ≤60 benchmark rows | carry last close forward; `is_ffilled=1`; the real resumption move books on the first real print | carried marks are **not** entry/exit candidates |
| ticker absent >60 rows (series break: delist/relist, feed death, basis change) | `close_used` blank — unmarkable; in-lot `close_oracle` still fills for endpoint/MFE/MAE continuity | same exclusion; `n_missing_close_days` counts the break |
| lot entry date unmarkable | lot **excluded**, counted in `position_lots_skipped_unmarkable_entry` | n/a (no episode) |

Rationale: short halts keep mark continuity and book the real
resumption move (a holder does experience the reopen auction); long
silences are breaks where pre/post prices are not return-comparable
(THAI 2021→2025), so no mark is carried and no fabricated gap move is
booked. The 60-row limit (~3 months) separates the two regimes;
THAI's 961 interior unmarkable days and THCOM's 50 newly-carried tail
days are the boundary cases.

## 3. Before/after re-score

Baseline reproduction under the *unmodified* engine matched the
committed scorecards exactly (neglect-liquidity +650.5% / Sharpe 1.11,
865 lots / 69 episodes / 26,903 path rows), confirming the data fetch
was faithful. All artifacts below were then regenerated under v3.

### Scorecards (`wave1-scorecards.{json,md}`)

| metric | before (legacy) | after (v3) |
|---|---|---|
| neglect-liquidity total_ret | +650.5% | +586.87% |
| CAGR / Sharpe / MaxDD | 20.24% / 1.11 / −63.66% | 19.27% / 1.06 / −63.80% |
| position_lots / episodes / path rows | 865 / 69 / 26,903 | 868 / 68 / 26,986 |
| lots skipped (unmarkable entry) | (silent) | 2 — counted |
| excess vs benchmark | +632.18pp | +568.55pp |
| mai-dual-momentum, sector-mom12 | — | **identical** |

The `status` field now reads `retire` (was `paper-priority` in the stale
committed card) — that is registry drift from dedc903 (Tony's PIT
retire decision), not a scoring change; `strategy-registry.json` is
untouched.

### Which days moved (`ledger_neglect-liquidity_set100_stocks.csv`)

Only **13 trading days** have >0.005pp daily-return deltas; everything
else is float noise. All divergence accrues by 2022-05-23 (equity ratio
0.9152 and flat thereafter):

| date | daily delta | cause |
|---|---|---|
| 2021-04-16 | **−4.118pp** | THAI halt resumption 4.08→2.40 (−41%) on ~10% weight |
| 2022-05-18 | −2.338pp | JTS gap resumption |
| 2020-08-17 | −1.192pp | THAI COVID-era gap resumption |
| 2016-09-26 | −0.241pp | JTS 16-day gap resumption |
| 2018-12-18, 2019-09-03/16, 2020-01-16, 2020-02-14, 2020-11-13, 2022-04-21/26, 2022-05-23 | −0.03…−0.31pp | smaller halt resumptions (SCB/GULF/TRUE/TIDLOR/BANPU windows) |

Two effects compound: (a) resumption moves now book (all negative
here — halted beaten-down names keep falling); (b) three previously
invisible THAI lots (entries 2021-03-31/05-31/06-30) now exist —
two are flat 0% stale-mark lots, one books the −51% restructuring
slide. Legacy had silently *skipped* all five THAI picks in the gap
window; v3 skips only the two beyond the carry limit (2021-08-31,
2021-09-30), counted in `position_lots_skipped_unmarkable_entry=2`.

`ledger_neglect-liquidity_set50_stocks.csv` is **byte-identical** —
no set50-held lot crossed a markable gap. `ledger_liquidity-gated-
momentum_*.csv` are unchanged stale files (retired strategy; not
regenerated — evidence persists per registry/pitfall convention).

### Position & Oracle artifacts

- `basket-position-lots.csv`: 1,735 → 1,738 rows; the only content
  additions are the three THAI lots above; no lot was dropped; 432
  rows differ only by renumbered `lot_id` (sequential IDs shift when
  lots are inserted — internal references stay consistent).
- `basket-position-episodes.csv`: 128 → 127 (THAI episode chain
  re-chunked around the new lots).
- `wave1-oracle-episodes.csv`: 824 → 162 rows — the 661 stale
  `liquidity-gated-momentum` rows are gone (retired before this
  session; expected shrink, evidence remains in git history +
  `respec-liqgate/`).
- `wave1-oracle-replay.json` neglect-liquidity (58 episodes):
  actual mean 360.1%→364.9%, median 10.78%→9.73%;
  hindsight capture mean 6.68%→4.93%, median 24.02%→23.23%;
  constrained capture mean 66.22%→65.44%, median 86.56%→85.03%;
  hindsight oracle mean 1910%→1942%, constrained oracle mean
  574.8%→586.6%. mai-dual-momentum: **zero diffs**.
- Stale-fill audit: v2 artifacts contained exactly **1** Oracle fill on
  a carried mark (THAI `…-e00060`, constrained exit 2021-05-24 — a
  price that never traded). v3: **0 stale fills across 107 basket
  Oracle episodes** (carried marks are excluded from candidacy).

### PIT-universe rescore (same v3 policy)

`set_pit_stocks/` (295 series harvested from the siamchart archive;
33 symbols had no archive rows) + `set_constituents_pit.csv` +
45-day liveness → `score_wave1_pit.py` re-run into
`docs/reports/neglect-liquidity-pit-universe-2026-12-14/`:

| universe | before | after (v3) |
|---|---|---|
| pit_set100 total_ret / Sharpe | −23.54% / −0.04 | **−22.87% / −0.03** |
| pit_set50 total_ret / Sharpe | −1.22% / 0.08 | **−1.22% / 0.08** (identical) |
| oracle episodes (set100) | 175 | 174 |

`position_lots_skipped_unmarkable_entry=0` in both PIT universes — the
45-day liveness gate already guarantees a fresh print at entry, so the
new exclusion never fires there. **The PIT-collapse verdict is
unchanged**: −22.9% vs +18.3% benchmark. The retirement stands; these
are corrected numbers, not a rescue.

## 4. Execution-realism audit

### 4.1 Liquidity / executable size — GAP (carded)

- `LIQUIDITY_FLOOR = 50M` THB/day gates **only** the retired
  liquidity-gated-momentum variant. Neglect-liquidity's score is
  `−L` — it *deliberately selects the least-liquid names*.
- Picks' turnover (252d median close×volume): **median 19.8M THB/day,
  p10 5.8M THB/day** (~$550k/~$160k at ~36 THB/USD).
- TOPN=10 equal weight → 10% of book per name, no participation cap.
  At a 20%-of-ADV single-day execution assumption the binding (p10)
  name caps the book at roughly **11.6M THB**; even at 5-day,
  30%-ADV slicing the realistic capacity is low single-digit M THB.
  The flat **0.15%/side** cost has no spread/impact term — for a
  5.8M THB/day name real impact dwarfs it.
- Verdict: headline basket returns are a *signal-quality* measure,
  not a deployable-capacity measure. Quantified capacity analysis +
  optional ADV-participation cost model → card
  `trading-execution-realism-capacity`.

### 4.2 Stale Yahoo / corporate-action effects — GAP (carded)

Prices are siamchart unadjusted EOD closes; no adjustment layer exists
anywhere in the pipeline (verified by grep — no `adjust`/`dividend`
handling in `experiments/trading-strategy-eval/`).

- **THAI** is the concrete case: 2021-02-24 4.08 → 2021-04-16 2.40
  (−41.2% post-halt reopen — a *real traded* print, booked under v3)
  then 2021-05-17 3.32 → 2025-08-04 10.50 (+216% across the
  delist/relist — a **share-basis break**, not a realizable return:
  old shares were extinguished in the restructuring). Verified **no
  committed lot spans the break** — entries inside it were unmarkable
  under both policies. But nothing in the pipeline *detects* basis
  breaks vs real moves; the 60-row carry limit is the only guard.
- SET corporate-action/dividend endpoints exist
  (`fetch_set_bulk.py`: `stock_corpaction`, `stock_divhist` XD) but sit
  behind Incapsula — never harvested for this panel.
- JTS shows the opposite extreme: genuine penny-stock volatility
  (top Oracle regret episode +19,158% actual, 2016→2022) — real, not
  a data artifact.
- Card `trading-corporate-action-total-return` for an adjustment
  layer + basis-break detection.

### 4.3 Dividend / total-return limitation — GAP (same card)

Unadjusted closes ⇒ **price return only**. Dividends are ignored for
both strategy and benchmark legs — the *relative* comparison is less
biased than the absolute levels, but over the 10.9y window a ~2–4%/yr
SET dividend yield is a material cumulative understatement (roughly
+25–50% relative on a buy-and-hold basis). No TR series exists in the
repo; quantifying needs the same corporate-action harvest.

### 4.4 Feed death / data freshness — GAP (carded)

THCOM's series silently ends 2026-09-25 (~52 trading days before panel
end). Under v3 it is carried ≤60 rows then goes unmarkable — correct
behavior — but nothing distinguishes "feed died" from "halt" at the
source, and THCOM is not currently held so no P&L impact today. The
PIT harvest also left 33 symbols with zero archive rows. Card
`trading-data-feed-freshness-monitor` for a per-ticker staleness
alert in the daily refresh chain.

### 4.5 Engine approximations (documented, low priority — no card)

- Fixed-weight daily returns between monthly rebalances (no
  weight-drift between resets) — canonical engine convention shared
  with the paper traders; second-order effect.
- Month-end-close execution convention with next-day return accrual;
  lot-level net returns use a flat 0.15%/side timing convention, not
  portfolio-attributed costs (already declared in the schema).
- Survivorship bias on current-constituent panels — resolved for
  neglect-liquidity via the PIT rescore (retired); still applies to
  any future current-universe scoring.

## 5. Remaining gaps → cards filed

| card | gap |
|---|---|
| `trading-execution-realism-capacity` | ADV-participation cost model + book-size capacity bound for the lowest-liquidity picks |
| `trading-corporate-action-total-return` | dividend/split/corporate-action harvest (siamchart divhist or Incapsula playwright path) → total-return series + basis-break detection (THAI class) |
| `trading-data-feed-freshness-monitor` | per-ticker feed-death vs halt distinction + staleness alert in the daily data refresh |

## 6. Reproduce

```bash
# data (gitignored): stock panels + PIT panel
python3 experiments/gold-thb-usd-causality/live/fetch_set50_stocks.py
python3 experiments/gold-thb-usd-causality/live/fetch_set100_stocks.py
python3 experiments/gold-thb-usd-causality/live/fetch_set_pit_stocks.py

# audit (read-only; writes JSON summary)
uv run --no-project --with pandas --with numpy \
  python experiments/trading-strategy-eval/audit_missing_closes.py \
  --data experiments/gold-thb-usd-causality/data \
  --report-dir docs/reports/trading-strategy-eval \
  --json-out docs/reports/trading-strategy-eval/data-quality-audit-missing-closes.json

# re-score + oracle + PIT respec (commands in experiments/trading-strategy-eval/README.md
# and the job YAML docs/ssot/jobs/experiments/2026-12-14-trading-data-quality-execution-realism.yml)
```

## 7. Provenance

- v2 artifacts remain in git history (`git show HEAD~:<path>`); v3
  files are versioned replacements under
  `basket-position-ledger/v3` — no silent rewriting.
- `respec-liqgate/` artifacts stay on the legacy policy (retired
  strategy, historical evidence).
- Registry untouched: no strategy promoted/demoted; neglect-liquidity's
  `retire` status predates this session (dedc903).
