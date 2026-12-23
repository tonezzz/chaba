# Dispatch outcome — trading-data-quality-execution-realism

Card: `trading-data-quality-execution-realism` · Branch:
`dispatch/20261214-191834-fix-and-audit-the-data-quality` · Commit:
`3bd62323033` (not pushed, per dispatch rules)

## What changed

**Missing-close policy made explicit (schema v2→v3).** Root cause of
the exposed bad behavior: `load_stock_panel` used
`base_close.reindex(cal, method="ffill")` on the union-indexed price
frame — the benchmark calendar is a subset of the union index, so
every benchmark day exact-matched a row and ticker-absent days
(halts/suspensions/delist/feed-death) returned NaN; NaN daily returns
were then zero-filled, silently erasing resumption moves.

Policy now (`basket-position-schema.json → missing_close_policy`):
scorer carries the last close forward ≤60 benchmark rows
(`MISSING_CLOSE_CARRY_LIMIT` ≈ 3 months); longer silences are
unmarkable series breaks (`close_used` blank); carried marks
(`is_ffilled=1`) are never Oracle entry/exit candidates; lots with no
markable entry are excluded and counted in the new
`position_lots_skipped_unmarkable_entry` metric.

**Patched (minimal):** `score_wave1.py` (bounded ffill + skip counter),
`oracle_replay.py` (`tradable` mask on Oracle entry/exit menus),
`score_wave1_pit.py` + `respec_liqgate_momentum.py` (3-tuple compat),
`basket-position-schema.json` (v3), `audit_missing_closes.py` (new
reproducible read-only audit), README guardrails.

## Findings / results

- Source panels are clean: **zero** missing/NaN/nonpositive closes;
  all gaps are absent rows. 1,981 (set100) / 2,121 (set50)
  benchmark-days-absent, concentrated in THAI (halt + 4y delist),
  THCOM (feed death 2026-09-25), JTS/BANPU/GULF/TRUE/TIDLOR/SCB.
- Pre-fix artifact had 52 blank `close_used` path rows / 11 lots; v3
  has 11 (one THAI lot beyond carry limit) + 164 `is_ffilled` rows.
- **Re-score impact** — neglect-liquidity SET100 (only affected
  strategy): total return **+650.5% → +586.87%** (−63.6pp), Sharpe
  1.11→1.06, MaxDD −63.66→−63.80. Exactly 13 trading days moved
  >0.005pp; largest 2021-04-16 **−4.12pp** (THAI −41% halt resumption
  on ~10% weight); all divergence complete by 2022-05-23.
  set50 ledger byte-identical; MAI + sector-mom12 bit-identical.
- **Lots:** +3 previously-invisible THAI lots (entries inside the
  2021 halt window); 2 picks still skipped beyond carry limit — now
  counted instead of silent. No lots dropped.
- **Oracle:** hindsight capture median 24.02→23.23%, constrained
  86.56→85.03%; stale-mark fills 1 (v2: THAI constrained exit
  2021-05-24, a price that never traded) → **0** across 107 episodes.
- **PIT rescore re-run under v3** (fetched `set_pit_stocks`, 295
  series): pit_set100 −23.54%→**−22.87%**, pit_set50 identical,
  `skipped_unmarkable=0` (45d liveness gate pre-filters). **Collapse
  verdict unchanged — retire stands.** Registry got an additive
  `pit_rescore.v3_rescore` block; no status changes anywhere.
- Stale `liquidity-gated-momentum` rows dropped from
  `wave1-oracle-episodes.csv` (retired strategy; expected shrink,
  evidence persists in git history + `respec-liqgate/`).

## Execution-realism gaps → carded (not silently fixed)

| card | gap |
|---|---|
| `trading-execution-realism-capacity` | no ADV/participation constraint; picks' median turnover 19.8M THB/day (p10 5.8M), flat 0.15% cost — capacity bound ~low single-digit M THB |
| `trading-corporate-action-total-return` | unadjusted closes: no dividends/TR, no corp-action adjustment; THAI +216% delist→relist is a basis break (no lot spans it today); SET CA API behind Incapsula |
| `trading-data-feed-freshness-monitor` | THCOM feed died 2026-09-25 silently; 33 PIT symbols have zero archive rows; nothing distinguishes feed death from halt |

Documented-not-carded: fixed-weight daily returns between monthly
rebalances; month-end-close execution convention; flat lot-level cost;
current-universe survivorship (resolved for neglect-liquidity via PIT
retire).

## How to verify

```bash
# audit (read-only, regenerates JSON)
uv run --no-project --with pandas --with numpy \
  python experiments/trading-strategy-eval/audit_missing_closes.py \
  --data experiments/gold-thb-usd-causality/data \
  --report-dir docs/reports/trading-strategy-eval

# full re-score chain (README has the commands)
python experiments/trading-strategy-eval/score_wave1.py --data experiments/gold-thb-usd-causality/data \
  --out docs/reports/trading-strategy-eval --paper-dir ~/set-eval/paper \
  --pit-scorecard docs/reports/neglect-liquidity-pit-universe-2026-12-14/pit-scorecard.json
python experiments/trading-strategy-eval/oracle_replay.py \
  --report-dir docs/reports/trading-strategy-eval --outdir docs/reports/trading-strategy-eval
```

Deliverables: `docs/reports/trading-strategy-eval/data-quality-
execution-realism.{md,json}`, `data-quality-audit-missing-closes.json`,
job evidence `docs/ssot/jobs/experiments/2026-12-14-trading-data-
quality-execution-realism.yml`, regenerated v3 artifacts under
`docs/reports/trading-strategy-eval/` +
`docs/reports/neglect-liquidity-pit-universe-2026-12-14/`.

## Notes for reviewer

- Baseline (pre-patch) re-score reproduced committed numbers exactly —
  the diff isolates the policy change, not data drift.
- `lot_id`s are sequential; inserting the 3 THAI lots renumbers later
  IDs — all cross-references (`lot_ids` in episodes) regenerated
  consistently in the same commit.
- `wave1-oracle-replay.md` shows a `liquidity-gated-momentum | 0`
  row — honest output for a retired strategy, left as-is.
- v2 artifacts preserved in git history; `respec-liqgate/` intentionally
  left on the legacy policy (retired-strategy provenance).

lessons:
- pandas `reindex(cal, method="ffill")` does NOT carry values when the target index is a subset of the source union index — exact matches short-circuit the fill; carry-forward needs a plain reindex + bounded `.ffill(limit=)`.
- Gitignored stock CSVs mean every fresh dispatch worktree must re-fetch panels (fetch_set50/100_stocks.py reuse /tmp zips — warm in ~min) AND fetch_set_pit_stocks.py for PIT rescoring; baseline-diff against committed artifacts first to prove fetch fidelity.
- Sequential `lot_id`s renumber when lots are inserted mid-history — diff position artifacts by (strategy,ticker,entry_date), not lot_id.
- `score_wave1.py --pit-scorecard` embeds pit-scorecard.json metrics into wave1-scorecards — re-run order matters: PIT respec → score_wave1 → oracle_replay.
- Regenerated scorecard `status` fields reflect CURRENT registry state, not the state at original generation — check registry before attributing diffs to code changes.
