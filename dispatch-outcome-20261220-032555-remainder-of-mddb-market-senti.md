# Dispatch outcome — market-sentiment MDDB history consumers (spec-gap remainder)

Card: mddb-market-sentiment-doc-is-rolling-1-d-c5888d-spec-gap
Parent: mddb-market-sentiment-doc-is-rolling-1-d-c5888d
Branch: dispatch/20261220-032555-remainder-of-mddb-market-senti
Prior phase: dispatch-outcome-20261220-030428-extend-the-publish-path-news-s.md
(commit 2d1e76ecfb4, merged — publish path writes
market-sentiment-YYYY-MM-DD docs to ada-cms-automation)

## What changed

### Consumer 1 — market-report page history sparkline
`scripts/ada/market-news-update.py` (owns `<!-- market:news -->` on the
market-report page, hourly timer on idc03):

- `sentiment_history(docs)` rebuilds `{asset: [(date, score)]}` from the
  append-only `market-sentiment-YYYY-MM-DD` docs — reuses the
  `ada-cms-automation` doc list `list_registry()` already fetches, so
  zero extra MDDB calls and no server-version-sensitive filter.
  Per-asset presence is the coverage signal (partial docs just lack
  unscored assets); malformed docs/entries skipped, never fatal.
- `render_history_line(hist, lang)` emits one italic line under the
  existing sentiment line:
  `*News-sentiment trend — gold ▁▂▃…█ (-0.37…+0.33) · baht … · SET …*`
  (th: `แนวโน้มเซนติเมนต์ข่าว`). Unicode 8-level block sparkline over the
  trailing 30 scored days per asset; assets with <3 days are dropped;
  nothing renders until coverage exists.
- `sentiment_history_sig()` (tail point + day-count per asset) folded
  into the block md5 — each new daily doc triggers exactly one page
  rewrite, same daily-cadence contract as the sentiment line.

### Consumer 2 — sentiment_overlay_eval re-test path
`experiments/gold-thb-usd-causality/research/sentiment_overlay_eval.py`:

- New `--sentiment-source mddb` (default `hist-csv` unchanged = the
  pre-registered GDELT construct). `load_sent_mddb()` pages `/v1/search`
  on `ada-cms-automation` with `filter {"history_date": {"exists": true}}`
  and rebuilds per-asset score Series — the LIVE lexicon/llm construct,
  no local sentiment files needed.
- The series feeds the same A/B/C machinery (`align_sent` ffill+shift(1)
  lookahead discipline unchanged). `mai_gate_block` gained a sentinel
  default so an explicit `None` (failed/empty mddb fetch) reports
  "insufficient coverage" rather than silently falling back to the GDELT
  CSV — construct mixing would corrupt the eval. `sector_gate_block`
  gained the <200-day guard it lacked (previously crashed on None).
- Honest gate: the live construct needs ~200 scored days, so the mddb
  re-test reports insufficient coverage until ~mid-2026 — the machinery
  is the deliverable; the verdict accrues with the series.

Trail doc: `docs/ssot/jobs/lab/2026-12-20-market-sentiment-consumers.yml`.

## Verification

- `python3 -m pytest tests/ada/test_market_news_sentiment.py` — **18/18
  pass** (6 new: history extraction/sort/partial-skip, en+th sparkline
  render, <3-day drop rule, tail-signature change detection, block
  placement inside `market:news`).
- `py_compile` clean on both edited scripts.
- Render smoke (synthetic 11-day history): en/th lines correct, sparkline
  width = scored days, digest sig tracks tail.
- `sentiment_overlay_eval.py` could not be executed here — pandas/scipy
  absent on tony-omen (lab venv lives on tony-dell); the mddb path is
  compile+review verified. First real run:
  `.venv/bin/python research/sentiment_overlay_eval.py --data data
  --sentiment-source mddb --out /tmp/sent_overlay_mddb.json`
- Live MDDB roundtrip: **blocked** — mddb-cms :11027 wedged all session
  (health + search + add all time out; same class as prior dispatch;
  cms-wedge-watchdog on idc03 owns recovery). Alternate endpoints
  (:11023/:11026/:11025) don't host ada-cms-automation.

## Done-when status

"After two consecutive daily runs, both days retrievable from MDDB
without local files" — the publish mechanism is merged and both
retrieval consumers are now delivered, but the literal criterion needs
two real scheduled runs on tony-dell after chaba-repo-sync lands the
code there (~06:30 ICT). Earliest first doc: `market-sentiment-2026-12-20`
or `-21`; second doc the following day. Verify with the search filter in
the trail doc, then `market-news-update.py --dry-run` shows the
sparkline.

spec_coverage:
  - item: "Extend publish path to append each day's per-asset scores to an append-only store (phase 1 — prior dispatch)"
    status: done
    note: "commit 2d1e76ecfb4 merged: publish_sentiment_history() upserts market-sentiment-YYYY-MM-DD with meta history_date/series; covered by prior outcome doc"
  - item: "Store option: second MDDB doc / per-date docs / meta-indexed entries searchable by date (phase 1)"
    status: done
    note: "per-date docs + meta history_date; /v1/search filter contract documented"
  - item: "Keep existing market-sentiment doc unchanged for the CMS page (phase 1)"
    status: done
    note: "first /v1/add byte-identical; market-news-update sentiment line untouched"
  - item: "Consumers: sentiment_overlay_eval re-test"
    status: done
    note: "--sentiment-source mddb rebuilds live-construct series from history docs; statistical re-test self-gates at ~200 scored days (honest insufficient-coverage until ~mid-2026)"
  - item: "Consumers: market-report page history sparkline"
    status: done
    note: "market:news block renders 30d per-asset Unicode sparkline en+th from history docs; md5-gated; 18/18 tests"
  - item: "Done-when: after two consecutive daily runs, both days retrievable from MDDB without local files"
    status: partial
    note: "needs two real scheduled runs post-merge+repo-sync on tony-dell; mddb-cms :11027 wedged all session so even one-doc retrieval unverifiable — consumers + retrieval contract delivered and unit-verified"

lessons:
  - mddb-cms :11027 wedge persists across sessions (health+search+add all time out while :11023/:11026 stay green) — check it first before planning any ada-cms-automation verification; cms-wedge-watchdog owns the restart.
  - market-news-update.py already fetches every ada-cms-automation doc via list_registry() — new per-date doc series are free to consume client-side; no need for the version-sensitive /v1/search meta filter on the page side.
  - When adding an alternate data source to an eval, use a sentinel default (not None) so 'fetch failed' can't silently fall back to a different construct's CSV — construct mixing corrupts results quietly.
  - The lab eval scripts need pandas/scipy which exist only in the tony-dell .venv — dispatch hosts can py_compile but not execute them; declare that limit in the outcome rather than faking a run.
