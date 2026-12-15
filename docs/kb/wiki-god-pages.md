# Per-God wiki pages — template & conventions

Card: `god-wiki-pages-template` (OPS-2457). Program design:
`Reports:Trading-Strategy-Evaluation-Program` §2 "One page per God".

## Namespace decision (2026-12-15)

**`Reports:Trading-Gods/<Name>`** — chosen over `Education:God-<name>`
because:

- `Reports:` already hosts the canonical master page
  (`Reports:Trading-Strategy-Evaluation-Program`) and its `/Journal`
  subpage — the per-God layer is the same evidence family.
- `Education:` is the lesson namespace (kind-gated `/lesson` door);
  strategy evidence is not curriculum.
- `Reports:` is allowlisted on the board-api `/wiki/page` door, so pages
  can be written without new ACL work.

## Page template (15 sections + sources)

Every God page carries, in order:

1. **Plain-language definition** — what it does in one paragraph.
2. **Edge hypothesis** — why it should work.
3. **When it fails** — the honest failure conditions.
4. **Baseline scorecard** — metrics table from
   `docs/reports/trading-strategy-eval/wave1-scorecards.json`
   (window, return, CAGR, Sharpe, maxDD, exposure, benchmark, costs).
5. **Equity curve** — mermaid `xychart-beta` year-end lines
   (strategy vs benchmark) when a ledger exists; table fallback always
   present. Wiki has the Mermaid extension installed.
6. **Drawdown** — max DD stat + pointer to the daily ledger CSV.
7. **Rolling Sharpe** — pending until automation computes the series.
8. **Exposure** — % of days invested from the ledger.
9. **Yearly/regime returns** — calendar-year table vs benchmark.
10. **Signal timeline** — rebalance/flip counts, shadow-alert journal
    pointer (`Reports:Trading-Strategy-Evaluation-Program/Journal`).
11. **Trade table** — worst/best closed episodes from
    `basket-position-episodes.csv`.
12. **Parameter sensitivity** — scorecard sensitivity lanes / respec
    variants.
13. **Oracle comparison** — canonical basket-Oracle capture/regret
    (pure vs constrained kept separate).
14. **Pros / cons**.
15. **Known failure modes**.
16. **Verdict & next experiment** — verdict state from the program's
    verdict ladder (reject/incubate/paper/pilot/adopt/retire) + the
    card that owns the next step.

Plus a `== Sources ==` section listing the repo artifacts the page was
generated from, and a footer noting generation date + that the repo is
the machine source of truth.

## How pages are produced

`experiments/trading-strategy-eval/god_wiki_pages.py` generates the
wikitext into `experiments/trading-strategy-eval/wiki-pages/*.wiki`
from `strategy-registry.json`, `wave1-scorecards.json`, the ledger CSVs
and `basket-position-episodes.csv`. Per-strategy prose (definition,
hypothesis, verdict, next experiment) is hand-maintained inside the
script's `build_pages()`.

Publish each file via the board-api write door:

```
POST https://idc03.taila0626a.ts.net:10000/wiki/page
{"title": "Reports:Trading-Gods/<Name>", "wikitext": "...",
 "summary": "...", "from": "devin"}
```

`/wiki/page` requires non-empty wikitext and allowlists
`Reports:`/`Education:`/`Infrastructure:` prefixes — it cannot blank a
page (the master-page blanking incidents came from a different writer
that sent empty text; this door 400s on empty).

## Keeping pages updated — recommendation

**Automate (follow-up card `god-benchmark-wiki-refresh`, already
carded).** Registry statuses change via dispatches; hand-editing 14+
pages per slice guarantees drift — the master benchmark table already
drifted once on 2026-12-14. Recommended shape: the refresh job
regenerates `wiki-pages/*.wiki` from the registry/scorecards on a
schedule (daily after scorecard regen, or post-merge on
`strategy-registry.json` changes), publishes changed pages via
`/wiki/page` behind a sha256 digest gate (same pattern as
`shadow_alerts.py`'s journal push), and touches ONLY machine-owned
blocks on the master page so hand-written narrative survives. Hand
prose sections (verdict rationale, next experiment) stay manual — the
generator carries them as data, so a registry status flip only rewrites
the status table cells.

Until automation lands, pages are refreshed **manually per slice**: run
`god_wiki_pages.py --emit`, review the diff of the `.wiki` files, and
publish changed pages.
