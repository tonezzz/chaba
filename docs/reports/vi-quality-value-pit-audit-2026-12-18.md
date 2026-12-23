# VI Quality-Value — PIT / lookahead audit (2026-12-18)

Card `vi-quality-value-pit-fundamentals-audit-11cc80` (AUD-0125). Read-only
evidence audit of the `vi-quality-value` God (`incubate-paper`; first real
quarterly mark due ~March 2026) before that mark lands. Frozen rules
untouched; this asks only whether the signal and its evidence are built on
lookahead. Machine-readable numbers:
`docs/reports/vi-quality-value-pit-audit-2026-12-18.json`
(regenerate: `python3 scripts/vi-qv-pit-audit.py`).

**Bottom line up front:** no lookahead found in the live signal or its
PIT-honest backtest evidence — but the canonical PIT book's excess return
is concentrated in a handful of tail names (Q4), and the insample
current-snapshot leg is materially flattered (Q1, already bounded in the
registry). **Recommendation: keep incubating** — the forward ledger is the
right arbiter; watch concentration at the March mark.

## Verdict summary

| # | Question | Verdict |
|---|---|---|
| 1 | PIT universe | **Split**: live book + bench = current-snapshot top-80 turnover — correct for forward OOS (scored/traded "now", bench reset each refresh), not retroactive lookahead. Insample `current80` leg IS a snapshot applied retroactively — biased, quantified below; the `pit` leg is clean. |
| 2 | Fundamentals timing | **Clean** (with documented residual): eval path keys Yahoo `asOfDate` + 150d publish lag (`vi-backtest.py:77-78,302-310`; `vi-th-pit-book.py:119,150`) — conservative vs SET's ~60–90d annual deadline + ingest; live scorer uses latest-filed data only. Residual: Yahoo serves latest-restated values (no as-first-reported vintages) — unquantified, small for TH large caps. |
| 3 | Survivorship | **Bounded-biased on insample, clean forward**: PIT universe includes delisted names where prices exist; 12 unscorable dark names = 3.6% of candidate-quarters → bench −2.0pp, book ~1–3pp (sibling audit). Forward book can't hold names it never picked; a held name that delists would freeze its mark (operational edge case, not lookahead). |
| 4 | Score sensitivity | **Edge does NOT survive tail exclusion for the canonical scorer**: dropping top-3+bottom-3 contributors per quarter takes pit:v1abs excess from ~+9pp to ~0pp; rank variant retains ~+22pp. Returns are tail-name-driven (BCP/PSL/PTTEP/RCL/AP recur). |

## 1. PIT universe — what feeds the panels

Two distinct panels exist; they must not be conflated:

- **Live/forward panel** (`vi-paper.py`, the thing the March mark scores):
  universe = `viscore.thai_universe(80)` — top-80 SET common stocks by
  median daily turnover (close×vol) over the **current year** from the
  siamchart EOD zip (`scripts/vi-score.py:200-223`, called at
  `vi-paper.py:1661`). This is a current snapshot — but it is evaluated
  *as of each refresh date*, never applied retroactively, so it is
  point-in-time-correct for forward OOS. The EW benchmark is reset to
  that day's scored universe every refresh (`vi-paper.py:1759-1764`), so
  book and bench always share the same as-of universe.
- **Insample evidence panel** (`vi-th-pit-book.py`, the backtest behind
  the registry headline): runs BOTH universes —
  - `current80`: the live snapshot applied at all 18 historical score
    dates (survivorship-biased by construction);
  - `pit`: per score date, SET50/SET100 `members_on` ∪ PIT top-80
    trailing-252d turnover from `set_pit_stocks`, liveness-gated
    (`vi-th-pit-book.py:294-356`) — true point-in-time membership,
    delisted names included where prices exist.

### Universe churn / snapshot bias (recomputed this audit)

Reconstructed both candidate sets per score date
(2022-06-30 → 2026-09-30, 18 dates) with the script's own functions
(`scripts/vi-qv-pit-audit.py`, JSON artifact):

- PIT candidates: **101–108 names per quarter**, churn of **0–10
  names per quarter** in each direction (entered/exited); **147 unique
  names** over the window.
- `current80` is a **fixed 80-name list** — zero churn by construction.
- **69 of the 147 PIT-union names are absent from current80** — i.e. the
  snapshot leg silently excludes ~47% of the names that were ever
  eligible. Of those 69: **10 are dead by window end** (price series
  ended >45d before 2026-12-14 — the delisted/frozen cohort) and 59 are
  still alive but no longer top-80/index members.
- Per-quarter, **25–42 PIT candidates (~25–40% of the eligible
  universe) are outside current80** at every single score date
  (highest early: 42/108 in 2022, lowest 25/101 in 2026-09).
- Reverse direction is small: only **2 current80 names (CPAXT, DIF)
  were never PIT-eligible at any score date** — the snapshot's bias is
  almost entirely *exclusion* of historically-eligible names, not
  inclusion of ineligible ones. (THCOM is in current80 despite having
  delisted 2026-09-25 — the current-year turnover zip still ranks its
  final sessions; a live-book edge case, see Q3.)

Does the backtest exclude later-delisted names? **Yes on the
`current80` leg** (they cannot be in today's top-80), **no on the `pit`
leg except the documented 12-name dark cohort** (no Yahoo fundamentals
→ unscorable; quantified in `pit-universe-delisted-2026-12-15.md`).

**Bias quantification:** already bounded by the sibling PIT rescore —
v1abs excess **+32.2pp (current80) → +10.4pp (pit)**, i.e. the snapshot
universe flattered measured excess by **~21.8pp**; residual dark-cohort
error ~1–3pp. This audit's churn numbers (25–42 excluded candidates per
quarter) are the mechanism behind that bound.

## 2. Fundamentals timing

Per-metric timing, from the actual code paths (`vi-backtest.py`
`metrics_at` → `vi-th-pit-book.py` `score_v1abs`/`score_rank` →
`vi-score.py` live):

| Input | Source | Availability key | Lag vs period end | Verdict |
|---|---|---|---|---|
| All annual fundamentals (NI, equity, debt, cash, EBIT, OCF, FCF, capex, R&D, revenue, goodwill, NPPE, shares) | Yahoo `fundamentals-timeseries`, annual types only | `asOfDate + 150d <= score_date` (`vi-backtest.py:302-310`; lag const `:77-78`; pit-book sets `vbt.LAG_DAYS=150` at `:150`) | ~150d enforced; true SET annual deadline ~60–90d + Yahoo ingest | **Clean** — 150d is conservative; sibling audit showed 60d would leave ~full year-end lookahead (+20.7 score pts naive) |
| Score-date price | first daily bar close on/after score date (`vi-backtest.py:405-413`) | bar timestamp | 0 | Clean |
| Live scorer inputs (vi-paper refresh) | Yahoo quoteSummary current snapshot + latest timeseries | fetch time = score time | n/a | Clean by construction — scores "now" with latest-filed data (max `asOfDate` 2025-12-31 ≈ FY2025 filed ~Mar–Apr 2026; ~8mo stale = conservative direction) |
| Universe membership / turnover | `members_on` PIT roster + trailing turnover from raw EOD (`vi-th-pit-book.py:316-356`) | date-keyed | 0 | Clean |

**Flags:**

- Yahoo timeseries carries **no filing/publication date** — `asOfDate`
  is fiscal period end. The 150d lag is the *only* PIT guard, and it is
  applied consistently in every backtest consumer (vi-backtest,
  vi-evaluate, vi-flags-backtest, vi-th-pit-book). Verified by
  `vi-score-pit-audit-2026-12-15.md` §2/§5.
- **Restatement caveat (unquantified):** Yahoo serves latest-known
  values per period — a backtest score can contain values *restated
  after* the 150d window. Same class of leak as EDGAR companyfacts
  (documented in the US audit §1). For TH large caps restatements are
  uncommon; no as-first-reported vintage source exists for TH.
- `vi-us-score.py --asof` PIT-mode caveat (price/Yahoo-fill stay
  "today") applies to the **US sleeve only** — VI-quality-value is
  TH-only per the registry (`exact_rules.universe`: "NO US names").
  Not a defect for this card's scope.

## 3. Survivorship

- **Forward book:** universe is today's top-80 — can only hold
  currently-listed names, which is the correct tradable universe for
  OOS. Bench = same names (`vi-paper.py:1759-1764`). No delisted-name
  contamination possible in picks; if a *held* name delists, its bars
  stop and the mark freezes at last price — operational edge case
  (THCOM delisted 2026-09-25 while still in the turnover zip), not
  lookahead.
- **Insample book:** `pit` leg includes delisted names wherever
  `set_pit_stocks` has prices (all 44 ever-member delisted names
  covered). The 12-name "dark cohort" (no Yahoo fundamentals →
  unscorable) = **67 of 1,872 candidate-quarters = 3.6%**
  (`pit-universe-delisted-2026-12-15.md` §2). Determinate bench
  correction: true PIT bench **−27.6% vs reported −25.6%** (−2.0pp —
  honest bench is *worse*, raising measured excess ~2pp). Book-side
  contamination under expected pick-share ~1.2pp (v1abs) / ~3.0pp
  (rank); residual survivorship bound on excess **~1–3pp plausible,
  15–24pp worst-case** (that report §5).
- This audit adds: of the 69 PIT-only names, **10 are dead by window
  end** — consistent with the dark-cohort magnitude; the other 59 are
  alive-but-fallen-out (a liquidity-snapshot bias, not delisting).

## 4. Score sensitivity — top-3/bottom-3 contributor exclusion

Method (`scripts/vi-qv-pit-audit.py`): rebuilt the exact TR price frame
(`tr_price_frame`, Yahoo-adjclose + 4%/yr proxy) for the union of all
book picks (69 names), replicated the sim's book leg line-for-line
(EW picks, `COST_RT=0.004` on one-side turnover, freeze-at-last-close),
then for each of the 18 rebalances ranked picks by standalone
quarter TR return and dropped the top-k and/or bottom-k
(`k=min(3,(n−3)//2)` — 1–3 per tail depending on book size).

**Replication check:** current80 legs reproduce the committed artifact
to ~1e-7 (max quarterly diff); pit legs drift ≤1.6pp/quarter because
the Yahoo bar cache and `set_pit_stocks` were refreshed after
2026-12-15 (adjclose revisions +3 trading days; window truncated to the
artifact's 2026-12-14 end). All deltas below are vs my recomputed base.

| leg:scorer | base total (mine / reported) | base excess vs bench | **drop top3+bottom3** excess | drop winners only | drop losers only |
|---|---|---|---|---|---|
| pit:v1abs (**live rule**) | −1.5% / −0.2% | +9.1pp / +10.4pp | **−0.1pp** | −56.9pp | +165.8pp |
| pit:rank | +32.7% / +36.4% | +43.3pp / +47.0pp | +21.9pp | −35.2pp | +176.9pp |
| current80:v1abs | +61.8% / +61.8% | +32.2pp | +11.5pp | −62.7pp | +211.1pp |
| current80:rank | +56.6% / +56.6% | +27.1pp | +3.1pp | −60.3pp | +171.6pp |

Recurring dropped names (both tails, v1abs PIT): BCP, PSL, PTTEP, RCL,
AP, TOP, BBL — the same large-cap liquid names dominate picks and
outcomes.

**Reading:** for the canonical live scorer, the *entire* PIT excess
(+10.4pp reported) sits inside the per-quarter top/bottom-3 names —
remove them and the book matches its bench. The rank-percentile scorer
keeps roughly half its excess (+21.9pp) under the same stress. The
winners-only/losers-only asymmetry (both catastrophic in opposite
directions) shows quarterly P&L is driven by idiosyncratic tail
outcomes in *both* tails — the book is not a broad quality-value
premium, it is a concentrated episodic bet. Consistent with the
registry's own flag: "scorer-semantics sensitivity is the biggest open
question" and the scorecard's "episodic edge" regime note.

This is **not** lookahead — it is evidence fragility. It does mean the
March mark should be read against a low prior: even the honest PIT
excess may be a few names' luck.

## Recommendation

**Keep incubating.** No lookahead found in the live signal (scored and
benchmarked as-of each refresh) or in the PIT-honest backtest evidence
(150d fundamentals lag, true membership universe, bounded survivorship).
The material findings are already-priced-in caveats (21.8pp snapshot
bound) plus one new fragility flag (tail concentration). The forward
paper ledger — not more insample work — is the correct arbiter; the
existing kill criteria (2 consecutive refreshes trailing bench,
Spearman ≤0) already cover a concentrated-edge unwind.

## Caveats / reproduction

- Q4 leave-out is a *stress diagnostic*, not a tradable variant: it
  drops up to ~half of each small book per quarter and uses standalone
  quarter returns (entry-close → exit-close TR) to rank contributors.
- PIT-leg recomputation drift (≤1.6pp/quarter) is cache-refresh noise,
  documented above; current80 legs are exact.
- TR proxy: names without Yahoo adjclose coverage earn raw close +
  flat 4%/yr (16 proxy + 3 mixed of the union scored universe;
  `vi-th-pit-book-tr-2026-12-15.md` coverage table). Delisting
  freeze-at-last-close means terminal losses beyond last trade are not
  in the data (bounds are if anything optimistic).
- Sources inspected: `scripts/vi-paper.py`, `scripts/vi-score.py`,
  `scripts/vi-backtest.py`, `scripts/vi-th-pit-book.py`,
  `scripts/vi-qv-pit-audit.py` (new), `experiments/trading-strategy-
  eval/strategy-registry.json`, `docs/reports/vi-paper-ledger.json`,
  `docs/reports/edge-exhaust/{vi-th-pit-book-tr,pit-universe-delisted,
  vi-score-pit-audit}-2026-12-15.*`, `docs/reports/trading-strategy-
  eval/vi-quality-value/scorecard.md`. Data: `set_pit_stocks` (siamchart
  EOD), `set_constituents_pit.csv`, Yahoo bars/timeseries caches,
  siamchart current-year turnover zip.
