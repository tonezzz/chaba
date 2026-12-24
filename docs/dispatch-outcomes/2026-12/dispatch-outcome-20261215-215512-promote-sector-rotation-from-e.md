# Dispatch outcome — god-sector-rotation-contract

Card: `docs/ssot/kanban/cards/god-sector-rotation-contract.yml`
Worktree: `dispatch-wt-20261215-215512-promote-sector-rotation-from-e`
Date: 2026-12-15 · Host: mn01 (heavy compute on tony-dell)

## Result: DONE — sector-mom12 is now a registered God under the
trading-strategy-evaluation contract. Verdict recommendation:
INCUBATE-PAPER (forward OOS holdout decides).

## What changed

### (a) Rules freeze — `experiments/trading-strategy-eval/strategy-registry.json`
- `sector-mom12` gained `"registered": "2026-12-14"` (exact_rules freeze
  commit ebde817b306; regime6m gate confirmed inside exact_rules).
- `exact_rules` left byte-identical → `definition_hash
  cdfb38eb186a7ca4` unchanged (verified against prior wave1 scorecard).

### (b) True holdout — same file
- New `holdout: {start: "2026-12-14", end: "2027-03-31"}` — frozen
  forward-OOS window. First OOS month-end decision 2026-12-31 via the
  `set-sector-paper` job; window covers the ≥63-paper-OOS-day TRL
  stage-7 gate; extension requires re-freeze.

### (c) PIT sector-membership check — registry `pit_sector_check` block
- `set_pit_sectors.csv` **is a current snapshot, NOT point-in-time** —
  same survivorship class as the membership bug, but bounded:
  - 7.55% of PIT member-months UNKNOWN sector (42 dead tickers,
    concentrated 2005–2009); excluded names underperformed ~0.5pp/month
    → exclusion mildly flatters group returns.
  - EoP→BoP membership fix does NOT collapse the edge (+358.3%→+362.7%,
    Sharpe 0.55→0.56) — the audit's lookahead did not inflate it.
  - Residual: historical sector reclassifications invisible to a
    snapshot; SET reclassifies rarely. Accept as caveat; rebuild PIT
    if a sector-history source appears.
  - Evidence: `docs/reports/edge-exhaust/sector-mom12-pit-2026-12-15.json`
    + `research/set_sector_pit_audit.py` (sibling card artifacts).

### (d) Basket-Oracle — NEW `experiments/trading-strategy-eval/score_sector_basket.py`
- Builds the tradeable stock-level expression of the mark-only rules:
  BoP PIT members (`members_on` at rebalance date, audit lag=1) of
  top-tercile fine sectors, group-balanced EW weights, regime6m gate,
  0.15% cost, canonical missing-close/delist policy
  (`sw.load_stock_panel`, `MISSING_CLOSE_CARRY_LIMIT=60`).
- Emits daily stock-basket ledger + `build_position_lots` →
  `build_position_episodes` → `oracle_replay.basket_position_episodes`.
- Ran on tony-dell (price panel `set_pit_stocks/` absent from sparse
  worktrees). Results in `docs/reports/trading-strategy-eval/sector-mom12/`:
  - BoP group ledger sanity: **+362.69%/Sharpe 0.56** — reproduces the
    stage-6 audit base exactly.
  - Stock-basket daily: **+339.4%** vs SET buy-hold **+120.0%**
    (excess +219.4pp), CAGR 7.7%, Sharpe 0.59, maxDD −41.5%,
    invested 57.2% of days, 125 rebalances, mean turnover 64.4% —
    retains ~94% of mark-only → **edge is implementable at stock level**.
  - Oracle: 1,093 closed episodes / 3,674 lots; actual mean +4.92%,
    constrained capture median +70.4%, hindsight capture median −4.4%
    (exit-timing lens; edge is selection+regime, not exits).
- Registry `basket_oracle` block filled with the result.

### (e) Wiki — `experiments/trading-strategy-eval/god_wiki_pages.py`
- Sector-Mom12 page rewritten (status, definition incl. basket
  expression, fails, signal timeline with PIT+basket numbers,
  pros/cons, verdict, sources); `ORACLE["sector-mom12"]` filled.
- `episodes_table()` extended to glob `*/basket-position-episodes.csv`
  subdirs so per-strategy episode ledgers render §11.
- Emitted + **published** `Reports:Trading-Gods/Sector-Mom12`
  (pageid 552, revid 1828); also republished MAI-Dual-Momentum +
  Neglect-Liquidity for wave1-regen consistency.

### Scorecard
- New `docs/reports/trading-strategy-eval/sector-mom12/scorecard.{json,md}`
  — per-strategy scorecard (vi-quality-value pattern); the wiki
  generator's glob picks it up as the God-page §4 source.
  verification=**verified** (window ends before registration + frozen
  holdout declared), verdict=**incubate**, with explicit caveat that
  the scored window doubles as the selection window.
- `wave1-scorecards.{json,md}` regenerated on tony-dell (data end
  2026-12-14): sector-mom12 now shows registered/holdout/verified.
  Retired basket strategies dropped per registry status; their
  evidence preserved via new
  `docs/reports/trading-strategy-eval/neglect-liquidity/scorecard.json`
  so the retired God's wiki page keeps its scorecard table.
- Trail doc: `docs/ssot/jobs/experiments/2026-12-15-god-sector-rotation-contract.yml`.

## Side effects worth knowing
- `mai-dual-momentum` verification flipped verified→insample-only in
  the regen: its window now ends 2026-12-14 == registered date (no
  holdout declared). Mechanical rule working as designed — it will
  need a holdout declaration to return to verified.
- `god_wiki_pages.py`'s Pit-Liquidity-Premium stub is stale vs its
  committed `.wiki` (that card updated the page without the
  generator); I preserved the committed `.wiki` and did not regenerate
  it — next full `--emit`+publish will clobber it unless the generator
  stub is updated.
- `wiki_benchmark_refresh` job regenerates God stubs from master —
  my published pages match what the merged generator will emit, so
  the divergence guard self-heals post-merge.

## How to verify
- `python3 -c "import json; json.load(open('experiments/trading-strategy-eval/strategy-registry.json'))"`
- `python3 -c "import json; json.load(open('docs/reports/trading-strategy-eval/sector-mom12/scorecard.json'))"`
- `python3 experiments/trading-strategy-eval/god_wiki_pages.py --emit` → diff `wiki-pages/Sector-Mom12.wiki`
- Reproduce basket numbers on tony-dell:
  `python3 score_sector_basket.py --repo ~/CascadeProjects/chaba --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data --out <outdir>`
- Wiki live: `Reports:Trading-Gods/Sector-Mom12` (pageid 552).

lessons:
- Sparse dispatch worktrees lack `set_pit_stocks/` — sector/stock-panel scorers must run on tony-dell's exec checkout via ssh+scp of the script to /tmp; keep --repo/--data args explicit.
- `wave1-scorecards.json` regen drops status=retire strategies — preserve a retired God's wiki §4 by dropping its old strategies[] entry into `docs/reports/trading-strategy-eval/<id>/scorecard.json` (the glob loader picks it up).
- Committed `.wiki` files can be ahead of `god_wiki_pages.py` (pit-liquidity-premium was hand/card-updated without the generator) — `--emit` clobbers them; revert files you don't own after emitting.
- score_wave1 `verification_for` treats window_end == registered as NOT pre-registration (`<` strict) — a one-day data advance can flip verified→insample-only; declared bounded holdouts are the durable fix.
- scp remote brace-expansion fails (`host:/path/{a,b}`); use rsync or separate scp calls.
