# Dispatch outcome — search-catalog-drift-detector (OPS-2424)

Card: `search-catalog-drift-detector` · branch `dispatch/25691219-015509-fanout-s-mddb-leg-now-self-exp` · commit `d592f3ca411`

## What changed

**`scripts/search/catalog-drift.py` — v1 → v2** (the drift detector the
card asked for; v1 landed 2026-12-14 covered only tony-dell dbs + counts):

- **Registry-driven coverage** — declared specs are now extracted from
  `ssot.search-indexes.yml` itself (`location:`/`check.path` tilde-form
  tokens + dir_glob path/pattern), matched with the same non-recursive
  segment-glob semantics as the audit probe. Replaces the hardcoded
  `COVERED_HARVEST_DBS`; a newly declared index auto-covers its store.
- **New drift legs:**
  - `~/bank-alerts/txns/*.jsonl` — bank-alert-parse output. The parent
    `bank-alerts` dir_glob is non-recursive, so this subdir can never be
    covered accidentally; all 13 files flagged live.
  - `gdrive:bank-statements/` recursive tree vs the UNION of every
    `_manifest*.jsonl` `drive_path` set, both diff directions. Unioning
    matters: `_manifest-gmail.jsonl` (123 rows) is what catalogs the
    early kasikorn PDFs — diffing only `_manifest.jsonl` false-positives
    123 "uncataloged" files.
  - MDDB `/v1/stats` planes vs declared index URLs — a plane serving
    collections with no `location:`/`check.url` declaring its
    scheme://host:port base is DRIFT. `:11027` (CMS plane: 21
    collections / ~524k docs incl. job-runs 501k,
    infrastructure-ssot 19.7k) has no registry entry → flagged live.
    Per-collection diff has no declared side (the `mddb` entry covers
    "all collections" per-plane), so collections roll up to counts +
    fanout-excluded/residue INFO.
- **`--alert`** — one board-api `/inbox` entry per drift item (label
  `catalog-drift`, medium priority; low for unreachable legs), deduped
  by `~/.local/state/catalog-drift-alerts.json` content signatures with
  a 168h repeat window. Still never writes the catalog.

**`ansible/playbooks/search-index-audit.yml`** — localhost play runs
`catalog-drift.py --json --alert` after the declared probes (`--alert`
omitted under `--check`; the leg itself keeps `check_mode: no` so
evidence is real). Drift lands in `summary.yml → catalog_drift` and a
"Show catalog drift findings" debug task; catalog drift does NOT fail
the audit (review signal, not an SLO breach).

**`docs/ssot/infrastructure/ssot.jobs.yml`** — search-index-audit note
updated for the new leg. **`docs/kb/search-catalog-drift.md`** — new
runbook (classes, alert semantics, declare-or-exclude procedure,
gotchas).

## Fanout sqlite probe — evaluation result: already shipped

`src_bank_txns` (commit `aefdf56568b`) already implements exactly what
the card asked: structured LIKE over `bank/account/description/
counterparty/channel/doc` on `~/bank-harvest/txns.db` via ssh, AND-of-
terms with a coverage-ranked any-term fuzzy fallback, freshness
`age_hours`, registered in `SOURCES`. Verified live:
`fanout.py "kasikorn" --sources bank-txns` → 3 txn-row hits in 0.1h-fresh
db. No change needed.

## Verified live

- `catalog-drift.py` → 2 real DRIFT items (bank-alerts-txns, mddb-plane
  :11027); gdrive tree↔manifest consistent (2331=2331, 0 uncataloged,
  0 stale); alert-yield table intact.
- `--alert` → `{'filed': 2, 'muted': 0, 'failed': 0}`; rerun inside the
  dedup window → `muted: 2` (unit-tested + confirmed in playbook run:
  `alerts: {filed: 0, muted: 2}` in summary.yml).
- Full `ansible-playbook playbooks/search-index-audit.yml` end-to-end on
  tony-dell: drift leg ok, `catalog_drift.ran: true` in
  `reports/ansible-benchmark/search-index-audit/25691218-190255/summary.yml`.
- `ansible-playbook --syntax-check` clean; pre-commit gates passed.

## Notes for review

- Two genuine drifts are now filed in focus-inbox (label
  `catalog-drift`): `~/bank-alerts/txns/` needs a declared entry or
  exclusion, and MDDB `:11027` needs an `mddb-cms`-style index entry
  (`check.type: http_health`, `expect_json_status: healthy` — its
  /health returns `status:healthy`, no `ok` field). Both are
  human-review catalog writes per the card's never-auto-write rule.
- Pre-existing, unrelated: the audit run FAILED on
  `yomi-line-index: stale` (db_age 1591h > slo 720h — yomi LINE session
  dead since ~2026-09). Not caused by this change; the weekly job
  presumably already fails on it. Worth a separate look.

lessons:
- gdrive:bank-statements has TWO manifest lanes (_manifest.jsonl +
  _manifest-gmail.jsonl) — always glob `_manifest*.jsonl` before
  diffing a Drive tree against "the manifest" or you false-positive
  every gmail-lane file.
- ansible dir_glob probes are non-recursive: a declared `dir/*.jsonl`
  check silently leaves `dir/subdir/*.jsonl` uncovered — drift
  detectors must apply the same single-segment `*` semantics.
- MDDB "declared" coverage is per-plane base URL, not per-collection —
  :11027 served 524k docs for weeks with zero registry entries because
  every check only looked at :11023.
- `python3 - <<EOF` heredocs own stdin in ansible shell tasks — pass
  payloads via environment variables, never args.stdin (existing
  pattern in search-index-probe.yml, reused here).
