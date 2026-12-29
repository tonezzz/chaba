# Dispatch outcome — tg-report-event-schema-freshness

Card: `tg-report-event-schema-freshness` (PHASE 2 of
`tg-report-system-consolidation`). Worktree:
`dispatch-wt-20261230-035322-parent-tg-report-system-consol`, branch
`dispatch/20261230-035322-parent-tg-report-system-consol`.

## What changed

**`scripts/board/publication.py`** — ReportEvent schema v2, additive:

- `validate_event` now normalizes `sections[{heading,body,freshness?}]`,
  `artifacts[{type:text|png|html,ref|path,caption?}]`, `sources[]`,
  `freshness{as_of,kind:live|eod|stmt|nav|weekly|quarterly}`,
  `actions[{label,url|command}]`.
- `media`/`artifacts` unified: both input keys feed one normalization;
  bare string refs get type inferred from extension; `ev["media"]`
  stays the flat ref list so existing consumers are unaffected;
  `(type,ref)` dedupe across both keys.
- Freshness lint: `ev["warnings"]` gets a warn (never a reject) when
  kind ∈ report|news|milestone lacks `freshness.kind`;
  `publish_event` surfaces `warnings` in its result dict.
- Badge helpers: `freshness_badge()` → `·live` / `·EOD` /
  `·stmt <Mon>` / `·NAV <date>` / `·wk` / `·qtr` (assessment §3d
  vocabulary); `badge_number_lines()` suffixes every digit-carrying
  line, idempotent.
- `TelegramSink.render`: body (220c) badged with the event badge;
  up to 3 sections rendered heading+body with per-section freshness
  falling back to the event badge.
- New `render_markdown(ev)` — the markdown body path: `## title`,
  meta line (kind/source/freshness/as_of/confidence), badged body,
  `###` sections with badges, artifacts list, sources, action links.

**Emitters backfilled:**

- `experiments/portfolio-snapshot/live/portfolio_digest.py` — imports
  `publication.py` for the canonical badge vocabulary (promotes the
  inline `·live`/`·sync` mark tag to schema badges): gold `·live`,
  funds `·NAV <date>`/`·stmt <Mon>`, SET `·live`/`·EOD`, cash `·stmt`,
  realized `·stmt`; mixed-freshness roll-up lines stay untagged rather
  than lie. History jsonl gains a structured `freshness` map.
- `experiments/gold-thb-usd-causality/live/gold_tg_report.py` — the
  30-min card now labels its live-overlay vs EOD split: px/usd_bg/
  thb_bg/r5/thb_st `·live` vs gates/med20/SMA200/hazard/lab `·EOD`,
  plus a `src:` provenance line; ladders and PnL tagged by inputs.
- `experiments/trading-strategy-eval/daily_loop.py` — `publish_event()`
  takes `freshness`+`sources` and puts them on the `/publish` payload:
  brief `kind=eod as_of=regime.as_of`, track+reconcile `kind=live
  as_of=day`. `mark_src` (previously journal-internal) is persisted on
  shadow book state and surfaces in `shadow_scoreboard`,
  `shadow_book_lines`, `reconcile_text`; the reconcile Marks line
  carries a per-source breakdown.

**Tests** — `tests/board/test_publication.py`: new `SchemaV2Test`
(12 tests) covering field acceptance, media/artifacts unify+dedupe,
type inference, validation errors, lint warn-not-reject, badge
vocabulary, `badge_number_lines` idempotence, TG-render badges,
section fallback, `render_markdown`, warnings in publish result.

**Trail doc** —
`docs/ssot/jobs/reports/2026-12-30-tg-report-event-schema-freshness.yml`.

## Verification

- `pytest tests/board/test_publication.py` — **121/121 pass**
  (includes the 12 new SchemaV2 tests).
- `pytest tests/board/test_board_api_mutations.py
  test_board_api_main.py test_board_api_reads.py` — green.
- `portfolio_digest.build()` smoke test with synthetic snapshot —
  every number line carries the correct per-kind badge.
- daily_loop-shaped `/publish` payload through `validate_event` +
  `TelegramSink.render` + `render_markdown` — `·live` on every number
  line, sources/meta render, no warnings when freshness declared.
- `py_compile` clean on all four touched source files.
- `/publish` live acceptance is post-merge by construction: board-api
  `do_publish` passes the body straight to `pub.publish_event` (no
  field whitelist), so the fields flow on deploy; schema tests are the
  pre-merge gate. Old code would silently drop the new keys — no 400.
- daily_loop's pandas/numpy test files can't run in this env (modules
  absent — pre-existing); changes there are additive kwargs + text
  appends, signature-compatible.

## Spec coverage

```yaml
spec_coverage:
  - item: "validate_event additive: sections[{heading,body,freshness?}], artifacts[{type,ref|path,caption?}] with media/artifacts unified, sources[], freshness{as_of,kind}, actions[{label,url}]"
    status: done
    note: "publication.py _norm_* helpers + validate_event wiring; SchemaV2Test.test_new_fields_accepted + unify/dedupe tests green"
  - item: "freshness lint: warn (not reject) when kind in (report,news,milestone) lacks freshness.kind"
    status: done
    note: "ev['warnings'] appended in validate_event; publish_event surfaces warnings; test_freshness_lint_warns_not_rejects"
  - item: "Renderer: freshness badge suffix on every number line (·live/·EOD/·stmt <month>/·NAV <date>/·wk/·qtr) in TelegramSink.render + markdown body path"
    status: done
    note: "freshness_badge + badge_number_lines; TelegramSink.render badged body+sections; render_markdown added; badge tests green"
  - item: "Backfill experiments/portfolio-snapshot/live/portfolio_digest.py (promote ·live mark tag to schema field)"
    status: done
    note: "badge() delegates to publication.freshness_badge; all number lines tagged; freshness_summary in history jsonl"
  - item: "Backfill experiments/gold-thb-usd-causality/live/gold_tg_report.py (label live-overlay vs EOD medians)"
    status: done
    note: "·live/·EOD tags per figure group + src: provenance line"
  - item: "Backfill experiments/trading-strategy-eval/daily_loop.py brief (mark_src surfaced)"
    status: done
    note: "freshness+sources on /publish payload (brief=eod, track/reconcile=live); mark_src persisted on books + in scoreboard/brief/reconcile text"
  - item: "Tests in tests/ for validate_event new fields"
    status: done
    note: "SchemaV2Test 12 tests in tests/board/test_publication.py"
  - item: "DONE WHEN: /publish accepts new fields (schema test green), 3 emitters tag freshness, badge visible in rendered TG text"
    status: done
    note: "schema tests green; emitters tag; TelegramSink.render verified emitting ·live/·EOD on number lines; live /publish flows on deploy (no field whitelist in do_publish)"
```

## Lessons

- `experiments/*/live/` scripts can import `scripts/board/publication.py`
  directly (pure/standalone) — the canonical badge vocabulary shouldn't
  be re-hardcoded per emitter.
- `daily_loop.py`'s `mark_src` existed only inside journal `detail` —
  persisting it on the shadow book state (`sb["mark_src"]`) is what
  makes it reachable by every downstream text renderer.
- `gate_lines().replace("\n", " ·EOD\n") + " ·EOD"` is a compact way to
  badge every line of a multi-line helper's output.
- Mixed-freshness aggregates (fund roll-up across nav+stmt legs) should
  stay unbadged rather than pick a lying label.
