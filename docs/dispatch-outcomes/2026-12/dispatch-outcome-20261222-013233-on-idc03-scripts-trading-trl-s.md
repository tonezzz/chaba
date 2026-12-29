# Dispatch outcome — trl-scoreboard-page (2026-12-22, idc03)

## What was built

`scripts/trading/trl-scoreboard.py` — the TRL funnel review surface
(card trl-scoreboard-page / KNB-2600). Strategy-centric counterpart to
the card-centric `trl_sweep.py` stage map:

- **Inputs (read-only):** stage artifacts
  `docs/reports/trading-lifecycle/<card>/stage-<n>.json` (validated via
  `trl_stage.validate_artifact`, same rules as the sweep),
  `experiments/trading-strategy-eval/strategy-registry.json`, and board
  card states via board-api `GET /cards` (loopback → tailnet fallback;
  degrades to `stage-map.json` rows when unreachable, `--no-board`
  forces degraded mode).
- **Row model:** artifacts grouped by the artifact `strategy` field —
  multiple cards feeding one strategy collapse to the highest stage
  (latest `created` wins per stage). Columns per spec: strategy,
  family (registry `family`), stage, verdict, sharpe/excess/IC,
  cost-verdict (+cost_model_version tag), pit-verdict, paper-age,
  artifact — plus registry status, gate state, days-in-stage, card +
  board column + sweep status. Sorted by stage desc.
- **Metric honesty:** sharpe/excess/IC = first numeric hit scanning the
  strategy's artifacts highest-stage first over declared dot-path
  lists, so a PAPER stage's tracking metrics never shadow VERDICT
  evidence; the JSON copy records which path+stage each cell came from.
- **Sections:** funnel table, registry-without-artifacts table
  (pre-TRL entries by registry status), intake (awaiting-entry vs
  legacy-done card counts), warnings.
- **Outputs:** `docs/reports/trading-lifecycle/scoreboard-<date>.md` +
  `.json` (always written unless `--no-report`); `--apply` POSTs the
  markdown to board-api `/report` as stable slug `trl-scoreboard`
  (create-mode upsert — same CMS page updates in place).

## Drive-by fix (in scope: scoreboard reads board card states)

`trl_sweep.fetch_cards` now paginates `/cards` (`limit=1000&offset=N`
until `truncated=false`). The board crossed 1000 cards and the sweep's
single page was silently truncating — the scoreboard's intake read 0
awaiting-entry vs the real 3, and the sweep's own stage-map was missing
in-scope cards. After the fix: 1089 cards, 81 in-scope (was 1000/28).
Worth a heads-up on the trl-sweep-job card — its next run sees ~45%
more in-scope cards than the 2026-12-20 map.

## Verified

- `python3 -m unittest tests.test_trl_scoreboard tests.test_trl_sweep
  tests.test_trl_stage` → 67 pass (13 new fixture tests: collect/group/
  latest-wins, row fields, stage-desc sort, registry-only, intake
  split, markdown columns, metric formatting, empty-funnel degrade).
- Live dry-run + `--apply` on idc03: `scoreboard-2026-12-22.{md,json}`
  written; `POST /report` → `created report page trl-scoreboard`;
  MDDB `ada-cms-pages/trl-scoreboard` confirmed readable with
  meta.title/summary set.
- Live funnel 2026-12-22: 3 strategies — sector-mom12 PAPER marginal
  (gate hold: paper_oos_days=1 < 63, sharpe 0.56 / excess +248.5pp /
  cost pass·v2 / pit pass / paper-age 1d), candlestick-pattern-reversals
  + stock-mom6 VERDICT dead terminal; 20 registry-only; 3 awaiting
  stage-0; 26 legacy.

## Spec coverage

```yaml
spec_coverage:
  - item: "scripts/trading/trl-scoreboard.py reads stage artifacts + strategy-registry + board card states"
    status: done
    note: "collect_artifacts (trl_stage validation) + registry join + board-api /cards w/ stage-map.json degrade; see scripts/trading/trl-scoreboard.py"
  - item: "-> docs/reports/trading-lifecycle/scoreboard-<date>.md"
    status: done
    note: "scoreboard-2026-12-22.md committed; regenerated each run"
  - item: "+ CMS page via /report endpoint"
    status: done
    note: "--apply POSTs /report slug=trl-scoreboard; live page verified via MDDB get"
  - item: "Columns: strategy, family, stage, verdict, sharpe/excess/IC, cost-verdict, pit-verdict, paper-age, artifact"
    status: done
    note: "all spec columns present verbatim + registry/gate/days/card extras; funnel table in scoreboard-2026-12-22.md"
  - item: "Sort by stage desc"
    status: done
    note: "rows.sort key (-stage, strategy); PAPER s7 > VERDICT s6 > SCREEN s1 in live output"
  - item: "Unittest on fixture set"
    status: done
    note: "tests/test_trl_scoreboard.py — 13 tests, tmp-repo fixtures, no network"
  - item: "DEPENDS on trl-schema-and-registry (can build against schema before sweep exists)"
    status: done
    note: "built on trl_stage.py + trading-lifecycle.yml + strategy-registry.json; stage-map.json is optional enrichment only — works with zero sweep output"
```

## Notes / follow-ups

- No systemd unit: the card asks for a regenerable surface, not a
  schedule. Sweep owns weekly cadence; scoreboard is on-demand
  (`--apply` after a sweep run, or standalone). Trail doc:
  `docs/ssot/jobs/trading/2026-12-22-trl-scoreboard.yml`.
- `family` column reads `registry.strategies[].family` — only the
  trendline-god family populates it today; most rows show `—`.
- Registry `status` column is extra (not in spec) but carries the
  pre-TRL lifecycle state the funnel table can't express.

## Lessons

- board-api `/cards` caps at 1000/page — any consumer fetching "all
  cards" must paginate `offset=` or silently lose the tail once the
  board grows (bit both trl_sweep and this scoreboard).
- `mode:"create"` on `/report` upserts by slug — stable slugs make
  generated pages self-updating; pass `meta.title` explicitly or the
  reports index falls back to the slug.
- Strategy-centric vs card-centric: TRL artifacts key on `strategy`,
  board cards key on card id — group artifacts by strategy and join
  card state through the artifact's `card`/dir name, not the reverse.
