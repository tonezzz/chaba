# Dispatch outcome — god-session-intraday-h0-eval1

Card: `god-session-intraday-h0-eval1` (OPS-2453) — discovery-pass eval of
the Session/Intraday God's four canonical H0 candidate setups on the
`set_intraday` Yahoo bar archive.

## Result

**Verdict: REJECT the eval1 candidate slate.** All four pre-registered
setups fail the ~30bp round-trip cost bar; three have ~zero gross edge:

- `orb1h` opening-range breakout: significantly **anti-predictive** on
  stocks (liq −7.8bp t=−7.0, all −8.2bp t=−8.3 gross) — SET intraday is
  mean-reverting at the 1h horizon, not trending. ≈0 on indexes.
- `fh1-cont` / `fh1-rev` first-hour momentum continuation/reversal:
  gross ≈0 everywhere (idx +2.0/−2.0bp, liq −1.1/+1.1, all ±0.3).
- `gap-fade` / `gap-cont` lunch-gap: the **only real gross effect** —
  stock-level fade +13.5bp (liq, day-t 7.5, clustered t 4.7) / +15.7bp
  (all, t 9.9, clustered t 6.5), IS/OOS stable — but breakeven RT
  ≈14–16bp vs the 30bp bar → logged as a **sub-cost watch item**, not a
  candidate. Index tier shows nothing.
- `auc-mom` close-auction drift: **unscorable** — Yahoo feed contains
  16:30 auction prints on ~2/483 days; the auction increment is not
  observable. `close-trend` proxy: gross ≈0.
- 15m sensitivity (orb15, gap15-fade, idx-only, ~40d): consistent with
  1h reads, sub-cost.

Per the card this is discovery only — no promotion. The God survives
solely on the pre-existing incumbent **CAND-1 breadth-conditioned
afternoon tilt** (INCUBATE forward-paper, baseline 2026-12-14); if its
forward paper also fails, the God retires cheaply. OOS arbiter =
forward re-run ~2027-01-25 on accumulated bars.

## What changed (dispatch branch, 3 commits)

- `2b0c13a` — registry **pre-registration** BEFORE scoring:
  `session-intraday` strategies[] entry with frozen rules;
  `multiple_testing.trials.cumulative_scored_variants` 1083 → 1106 (+23
  scored variants = 7 rules × 3 tiers on 1h + 2 on 15m).
- `339b780` — registry evaluation+decision blocks (decision=reject,
  watch item noted) and `god_wiki_pages.py` Session-Intraday prose +
  regenerated `wiki-pages/Session-Intraday.wiki`.
- `5c480df` — scorecard + machine output + eval script:
  - `docs/reports/trading-strategy-eval/session-intraday-h0-eval1-2026-12-15.{md,json}`
  - `experiments/trading-strategy-eval/session_intraday_eval1.py`

## Wiki publish

`Reports:Trading-Gods/Session-Intraday` updated via board-api
`/wiki/page` (revid 1832, ok:true). Note: `god_wiki_pages.py --emit`
also regenerated `Pit-Liquidity-Premium.wiki` with a **stale regression**
(generator prose predates a hand-updated committed .wiki) — reverted,
not committed; flag for whoever owns that page's generator block.

## How to verify

- Scorecard: `docs/reports/trading-strategy-eval/session-intraday-h0-eval1-2026-12-15.md`
- Numbers: same-name `.json` (per-variant gross/net, day-t, clustered
  edge, IS/OOS, regime/year splits, portfolio Sharpe/maxDD).
- Reproduce: `uv run --no-project --with pandas --with numpy python
  experiments/trading-strategy-eval/session_intraday_eval1.py --data
  experiments/gold-thb-usd-causality/data/set_intraday` (data is
  gitignored; copy from tony-dell exec checkout or point --data there).
- Registry: `experiments/trading-strategy-eval/strategy-registry.json`
  → `strategies[id=session-intraday].decision.outcome == "reject"`.

lessons:
- `god_wiki_pages.py --emit` regenerates ALL God pages — a stale
  hand-maintained block (Pit-Liquidity-Premium) silently regresses the
  committed .wiki; always `git diff` every changed .wiki and revert
  unrelated ones before committing.
- Yahoo `set_intraday` bars never contain ≥16:30 auction prints (~2/483
  days on 1h) — any close-auction strategy is untestable on this feed;
  check print coverage before pre-registering auction-window rules.
- Session compaction can sweep uncommitted work into the
  "Compaction summary" commit — verify `git show --stat` on checkpoint
  commits so deliverables aren't stranded under a summary message.
