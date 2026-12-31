# Trading Gods assessment — 2026-12-31

Card: `trading-gods-assessment-2026-12-31` (OPS-3804). Report-request from
Tony's 2026-12-31 chat: assess current data/tools for the Trading Gods
program, catalog all Gods, propose new Gods, and improve how new Gods
enter the ansible iteration loop. Assessment was delivered in session;
this document is the durable record. Verified against the shared data
tier (`$DATA_DIR/gold-thb-usd-causality/data`) on 2027-01-01.

## 1. Untapped data / tool assets

| Asset | Location | Coverage (verified) | State | Enabling work |
|---|---|---|---|---|
| SET50 fundamentals filings/factsheets | `experiments/gold-thb-usd-causality/data/set50_factsheets/` (`filings/`, `mda_pdfs/`, `f45_pdfs/`, `api/`, `panels/`) + `fundamentals_panel.jsonl` (~32k rows, mostly endpoint metadata) | ~1.3G collected | **Unparsed** — needs filings→panel extraction; NOT in shared tier (size), pull live from tony-dell exec checkout | OPS-3813 `set50-filings-fundamentals-extract` (backlog, high) |
| TFEX SET50 options chain | `data/tfex/options/YYYY-MM-DD/`, `series/`, `futures/`, `s50_front_month.csv` | accumulating since ~2026-12-25 | Collecting; eval-eligible ~2027-02 | registry `tfex-options-sentiment` (`data_ready_after: 2027-02-01`) |
| SET biglot / shortsale intraday flow | `data/settrade_flow/biglot_*.jsonl`, `shortsales_*.jsonl` | since 2026-12-24 | Collecting; eval-eligible ~2027-02 | registry `set-biglot-flow` (`data_ready_after: 2027-02-01`) |
| GDELT news sentiment (SET/XAU/THB) | `news_sentiment_{set,xau,thb}_hist.csv` + `*_lexicon.csv` | SET: 2021-01-01 → 2026-12-13 (2,173 rows) | Parsed, scored daily; sentiment_eval.py + score_window.py variants exist | OPS-3814 `set-news-sentiment-drift` (backlog) |
| NVDR investor-type flow | `set_nvdr_{stock,sector,method,comparative,overview}_daily.csv`, `set_nvdr_outstanding.csv` | stock daily 2026-11-30 → 2026-12-29 (9,113 rows); monthly wayback 2022+ | Collected; per-stock investor-type probe returned negative (fwd1 IC ~0.00–0.03) | feeds `set-short-interest` (`data_ready_after: 2027-01-18`) |
| Short-sale daily | `set_short_sales_daily.csv` | 2026-12-18 → 2026-12-29 (1,894 rows) | Collecting | registry `set-short-interest` |
| form59 / insider sells | `form59_sells/trades_*.jsonl`, `set_insider_sells.json` | trades 2026-08-30 → 2026-12-28 | Parsed; veto-overlay candidate verified read-only | OPS-3817 `set-insider-selling-veto` (done) |
| GLD flows + COT + macro | `gld_flows.csv` (2004-11-18 → 2026-12-28, 5,767 rows), `gld.csv`, `cot_gc.csv`, `cot_si.csv`, `dgs2/dfii5/dxy/breakeven10y` | GLD 22y, COT/macro long history | Parsed; composite candidate verified read-only | OPS-3816 `gold-flow-composite` (done) |
| SET50 factsheets API panel | `set50_factsheets/api/`, `panels/` | collected | Endpoint-metadata heavy; extraction pending with OPS-3813 | OPS-3813 |

## 2. God catalog (current state)

- **Program registry**: `experiments/trading-strategy-eval/strategy-registry.json`
  — 43 strategies: 16 `candidate`, 10 `incubate-paper`, 9 `dead`,
  6 `reject`, 2 `retire` (waves 1–3 + meta-policy layer).
- **Unified funnel**: `docs/reports/trading-lifecycle/exploration-catalog.md`
  (generated 2026-12-31) — 111 entries across strategy-registry, TRL
  artifacts, theories, idea-register, event-taxonomy and paper jobs;
  73 active / 38 graveyard; live forward-OOS scoreboard included.
  Regenerate: `python3 scripts/trading/exploration-catalog.py`.
- **TRL stage artifacts**: `docs/reports/trading-lifecycle/<id>/stage-N.json`;
  stage map at `docs/reports/trading-lifecycle/stage-map.json`.
- **Per-God wiki layer**: `Reports:Trading-Gods/<Name>` pages per
  `docs/kb/wiki-god-pages.md` (15-section panel template).

## 3. Proposed new Gods → disposition

| Proposal | Horizon | Disposition |
|---|---|---|
| `set-fundamental-value` | H3m | Registry wave-3 candidate; gated on OPS-3813 filings→panel extraction |
| `set-foreign-flow-regime` | H1m | **Downgraded** — graveyard check: direction-prediction already NULL (OPS-2625 + set-investor-flow-2026-12-28: monthly foreign-flow IC ~coin-flip, NVDR per-stock fwd1 IC ~0.00–0.03) |
| `set-news-sentiment-drift` | H1w | OPS-3814 carded (TRL IDEA→scored candidate path) |
| `set-short-interest` | H1w–H1m | Registry wave-3 candidate, `data_ready_after: 2027-01-18` |
| `tfex-options-sentiment` | H1w–H1m | Registry wave-3 candidate, `data_ready_after: 2027-02-01` |
| `set-biglot-flow` | H0–H1w | Registry wave-3 candidate, `data_ready_after: 2027-02-01` |
| `set-insider-selling-veto` | overlay | OPS-3817 done — read-only feasibility verified |
| PEAD earnings-drift | H1w–H1m | OPS-3815 done — read-only feasibility verified |
| `gold-flow-composite` | H1w–H1m | OPS-3816 done — read-only feasibility verified |

Wave-3 registry entries committed `da309e7fef0` (single-writer card
OPS-3818, done) — concurrent eval dispatches write scorecards only;
verdicts flow through the registry-sync/milestone path.

## 4. Loop efficiency → OPS-3819 `trading-god-eval-loop-efficiency` (backlog, low)

Four improvements spec'd from this assessment:

1. **god-scaffold template** — new God = one eval script + one registry
   block emitting scorecard/ledgers/Oracle in the standard schema.
2. **registry `data_ready_after` / `min_bars` gates** — candidates
   self-report scoring eligibility (wave-3 entries already carry the
   field; generalize the session-intraday checkpoint pattern).
3. **`ansible/playbooks/trading-god-wave.yml`** — batch N registered
   evals on the exec checkout into one tournament JSON in
   `wave2_tournament.py` verdict format; `--check` dry-run default,
   apply gated by card_id (model on `trading-lifecycle-sweep.yml`).
   Done-when: usable for the wave-3 evals.
4. **exploration-catalog funnel extension** — include
   strategy-registry candidates/incubate-paper so TRL sweeps and the
   catalog audit see the same population. Done-when: reflected in next
   `exploration-catalog.py` run.

## 5. Deliverable status

Per-God cards filed 2026-12-31 via board-api: OPS-3813 (fundamentals
extract, high), OPS-3814 (news-sentiment-drift), OPS-3815 (PEAD, done),
OPS-3816 (gold-flow-composite, done), OPS-3817 (insider-selling-veto,
done), OPS-3818 (wave-3 registry, done), OPS-3819 (loop efficiency,
backlog). Candidates still accumulating data live in the registry with
`data_ready_after` gates rather than as cards. Tony's prioritization of
the two open build cards (3813, 3814) and the efficiency card (3819) is
the remaining decision — all are on the board.
