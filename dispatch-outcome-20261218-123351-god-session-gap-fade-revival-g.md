# Dispatch outcome — god-session-gap-fade-revival

Card: `god-session-gap-fade-revival` (OPS-2644) — revival eval of the
eval1 lunch-gap-fade watch item: gap-down-long + cheaper execution
path, same falsification contract (frozen rules before scoring).

## Result

**Verdict: REJECT the revival slate — no candidate; the watch item is
now characterized and closed.** 13 pre-registered variants
(`gapdn-long`, `gapdn-deep` ≤−1%, `gapdn-long-lim10/lim25` ×
{idx,liq,all} on 1h + `gapdn-long-15m` on liq) scored on 50,102
symbol-days (set_intraday 1h, 2024-12-16 → 2026-12-17; rsynced
read-only from tony-dell exec checkout — gitignored runtime data).

- **gap-down-long CONFIRMED as the executable form** — isolating
  `lunch_gap<0 → long pm_open→day_close` strengthens the effect:
  +16.7bp/trade gross liq (day-t +5.1, clustered edge t=7.1), +18.5bp
  all (day-t +6.9, clustered t=19.6), IS/OOS stable, long-only (no SET
  shorting). **Still sub-cost**: breakeven RT ~16.7–18.5bp vs the 30bp
  registry bar; day-net positive only at ≤10–15bp RT.
- **Cheaper execution via passive limits FALSIFIED** — lim10 gross
  goes *negative* (−2.9 liq / −11.3 all); lim25 underperforms plain
  market entry (+12.1 vs +16.7 liq; +3.6 vs +18.5 all). Fill stats
  show why: ~53% fill rate but filled-days market-entry gross is
  −12.8/−21.2bp vs +16.7/+18.4bp on all gap-down days — resting bids
  select exactly the failing fades (adverse selection).
- **gapdn-deep** (gap ≤ −1%): the only per-trade net-positive cell
  (+15.4bp `all` @30bp RT, +45.4bp gross) but day-level net t = −0.3,
  no liq replication (n=110, t=0.5), concentrated in the
  survivorship-flagged thin tier → microstructure signature, not alpha.
- **15m precise window** (true 14:30 open, liq, 38d): +3.4bp gross,
  t=0.9 — provisional, does not confirm.
- idx tier: nothing everywhere — the effect stays stock-level
  microstructure.

God unaffected: survives on incumbent CAND-1 breadth-conditioned pm
tilt (INCUBATE forward-paper); ~2027-01-25 forward re-run remains OOS
arbiter. Remaining revival paths recorded: real SET ≤15bp RT cost
evidence, or ~6mo more 15m/5m accumulation — either needs fresh
registration.

## What changed (dispatch branch, 2 commits)

- `e3e7a14` — registry **pre-registration BEFORE scoring**:
  `exact_rules.revival_2026_12_18` frozen rules + gap-distribution
  calibration; `multiple_testing.trials` 1106 → 1119 (+13).
- `b38a80b` — results: scorecard md+json, eval script, registry
  evaluation/decision update (outcome stays `reject`), wiki
  generator prose + regenerated `Session-Intraday.wiki`.

## Deliverables

- `docs/reports/trading-strategy-eval/session-gapfade-revival-2026-12-18.{md,json}`
- `experiments/trading-strategy-eval/session_gapfade_revival.py`
- `experiments/trading-strategy-eval/strategy-registry.json` (revival
  block, trials, evaluation/decision)
- `experiments/trading-strategy-eval/god_wiki_pages.py` +
  `wiki-pages/Session-Intraday.wiki`
- Wiki published: `Reports:Trading-Gods/Session-Intraday` revid 2041.

## How to verify

- Scorecard: `docs/reports/trading-strategy-eval/session-gapfade-revival-2026-12-18.md`
- Machine output: same-name `.json` (per-variant gross/net, day-t,
  clustered edge, IS/OOS, regime/year, cost grid {5..30}bp, fill
  diagnostics).
- Reproduce: needs the gitignored `set_intraday` archive — rsync from
  `tony-dell-m2m:~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/set_intraday`
  into `experiments/gold-thb-usd-causality/data/set_intraday`, then
  `/tmp/gapfade-venv/bin/python experiments/trading-strategy-eval/session_gapfade_revival.py
  --data experiments/gold-thb-usd-causality/data/set_intraday
  --out docs/reports/trading-strategy-eval`
  (panel build ~5 min; `--panel-cache` reuses a pickled panel).
- Registry: `strategies[id=session-intraday].decision.outcome ==
  "reject"`, decision.card == `god-session-gap-fade-revival`.

lessons:
- Card specs truncated inside comms text (~500 chars) — when a dispatch
  card has no `spec:` field, `ssh idc03 cat` the served-checkout YAML
  AND reconstruct intent from title + parent report; the card file may
  not exist on origin/master yet (board-api writes land pre-merge).
- `god_wiki_pages.py --emit` regenerates ALL God pages — the known
  Pit-Liquidity-Premium stale-regression recurred; `git checkout` the
  unrelated .wiki before committing (lesson from eval1 confirmed).
- Limit-order backtests on 1h bars: fill = bar-low ≤ limit selects
  adversely (fills cluster on continuing moves) — always report
  filled-days vs all-days market-entry gross alongside fill rate.
- `set_intraday` on tony-dell is reachable via `ssh tony-dell-m2m`
  (100.68.142.13:8222) from con01; rsync the whole dir (~41M) — the
  gitignored data path is identical across checkouts.
- Per-trade mean vs day-collapsed mean can disagree wildly on
  clustered event strategies (gapdn-deep: +15.4bp vs −2.0bp) — the
  day-level clustered stats are the arbiter, quote them first.
