# Sleeve tapes — Phase 0 unified board (OPS-2712 / trading-meta-policy-chess-layer)

Daily mark-only NAV + position tapes for every candidate book, re-based onto
one common basis so Phase 3 can combine them into a single meta-policy NAV.

- Builder: `experiments/trading-strategy-eval/sleeve_tapes.py`
- Manifest (machine-readable, per-sleeve basis + stats + not-covered list):
  `manifest.json`
- Contract smoke: `oracle-bound-smoke.{json,md}` — all six tapes parse through
  `stress_replay.py oracle-bound` (see note below).

## Common basis

| element | convention |
|---|---|
| universe | `set_pit_stocks` PIT panel (`set_constituents_pit.csv`) |
| equity marks | `set_pit_stocks_tr` `tr_close` (total return) |
| equity costs | `cost_model_v2` per-name per-date bps/side (`data/cost-model-v2/cost_panel.pkl`) |
| nav | starts at 1.0 on each sleeve's first tape date |
| timing | weights fixed at decision-date close, first earn next trading day |
| delist | bounded 60-row ffill carry on the TR panel; dead names flat-line until next rebalance |

Selection logic is **not** re-run on the new basis — each sleeve keeps its
frozen selections on its canonical price basis; only mark-to-market and costs
are re-based (see per-sleeve `selection_price_basis` / `mark_price_basis` /
`cost_basis` in `manifest.json`).

## Tape formats

- `<sleeve>/nav.csv` — one row per trading day: `date,nav` plus
  `invested,gross_short,n_long,n_short,turnover_bps,cost_bps` and sleeve
  extras (`regime_up`, `n_pick`, `holdings` for sector-mom12;
  `pos` for the MAI passthroughs). Compatible with `stress_replay.py` tape
  parsing (`date` + `nav`/`eq`).
- `<sleeve>/positions.csv` — `date,symbol,weight`, signed fraction of
  same-day NAV (negative = short). Long-only sleeves are all-positive;
  sector-mom12-ls carries negative weights on the short leg.

## Sleeves

| sleeve | window | total ret | CAGR | Sharpe(d) | maxDD | invested% | basis notes |
|---|---|---|---|---|---|---|---|
| sector-mom12 | 2007-01-03→2026-12-23 | +638.3% | 10.53% | 0.772 | −33.7% | 57.1 | BoP fine-sector top-tercile mom12, regime6m gate; rebuilt daily on TR+cost-v2; `regime_up` carried for Phase 1/3 |
| sector-mom12-ls | 2007-01-03→2026-12-23 | +237.5% | 6.28% | 0.644 | −27.3% | 57.1 | same book + short leg via `set_sector_ls_v2.simulate` emit_holdings; borrow 3.5%/yr + roll 10bp×\|dw_short\| on top of cost-v2 |
| vi-quality-value | 2022-06-30→2026-12-23 | +2.6% | 0.57% | 0.128 | −45.7% | 100.0 | quarterly PIT selections from committed `vi-th-pit-book-tr-2026-12-15.json` (pit:v1abs); re-marked daily on TR panel, cost-v2 at entries |
| mai-dual-mom | 2015-06-02→2026-12-11 | +75.1% | 4.98% | 0.626 | −20.9% | 24.3 | committed ledger re-emitted verbatim (MAI index has no TR series; costs already netted in `eq`) |
| mai-dual-mom-sma200 | 2015-06-02→2026-12-17 | +97.3% | 6.07% | 0.761 | −15.2% | 22.5 | same passthrough for the sma200-entry candidate ledger |
| gold-thb-bh | 1991-06-21→2026-12-18 | +1223.6% | 7.55% | 0.471 | −42.8% | 100.0 | XAU spot spliced + GC=F tail × USDTHB — the asset leg for switching rules, not a strategy claim |

Returns are **not comparable across sleeves as performance verdicts** — each
sleeve keeps its own window and cost conventions where the canonical basis has
no TR equivalent (documented per-sleeve in the manifest). They exist so Phase 3
can weight/switch them on one marking basis.

## Verification vs canonical ledgers

- sector-mom12: regime gate and invested flag agree on **239/239** decision
  rows vs `sector-mom12/ledger_sector_basket_daily.csv`; daily-return
  correlation 0.989 (residual = TR marking + cost-v2 vs raw+flat-cost).
- sector-mom12-ls: monthly-return correlation **0.987** vs
  `set-sector-ls-v2-ledger/ledger_ls_sector-mom12-ls_mom12_regime6m_lsv2.csv`
  at all 239 earn-months.
- vi-quality-value: quarterly book returns match the source JSON within
  ~0.1–1.4pp (marking-basis drift; selections identical).
- mai-dual-mom / -sma200: verbatim re-emit of committed ledgers.

## Not covered

See `manifest.json → not_covered`. Headlines: intraday/session books (wrong
horizon), trend-donchian family (30+ parameterized ledgers — canonical-cell
selection needed first), donchian-overlay (exposure overlay, not a standalone
book), mai-ord100-flat (forward paper ledger lives on tony-dell), dead/reject
entries, unscored hypotheses, and the Phase-expansion sleeves (CAND-1 breadth,
LS borrow-aware variants).

## Regenerate

```bash
python experiments/trading-strategy-eval/sleeve_tapes.py \
  --data experiments/gold-thb-usd-causality/data \
  --cost-panel data/cost-model-v2/cost_panel.pkl \
  --out docs/reports/trading-strategy-eval/sleeve-tapes
```

`data/` inputs are gitignored tier data; on a fresh checkout symlink
`experiments/gold-thb-usd-causality/data` and `data/cost-model-v2/` per
`docs/kb/shared-data-tier.md`. Python env needs pandas+numpy
(`/home/tony/CascadeProjects/trade/venv/bin/python` on idc02).

## oracle-bound smoke note

`oracle-bound-smoke.*` runs `stress_replay.py oracle-bound` over all six tapes.
Every tape parses and produces per-episode stats. The contract check reports
`regime_flips is null` violations for the four tapes without a regime-label
column — **expected at Phase 0**: the regime label is the Phase-1 frozen map,
and the regime-column requirement binds the Phase-3 *combined meta-policy*
tape, not the sleeve inputs. sector-mom12 / sector-mom12-ls pass clean because
they already carry their own `regime_up` gate column.
