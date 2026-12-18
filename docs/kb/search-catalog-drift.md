# Search catalog drift detection

Card `search-catalog-drift-detector` (OPS-2424), built 2026-12-19.

The search catalogs are manual: `ssot.search-indexes.yml` (what can be
searched + freshness contract) and `ssot.data-catalog.yml` (what data
exists). Stores appear on the fleet without anyone declaring them —
txns.db existed 2026-12-07→14 uncataloged, and the drift keeps coming
(bank-alert-parse `txns/` output, the MDDB CMS plane :11027, any future
source). `scripts/search/catalog-drift.py` is the detector; it diffs
discovered-vs-declared per source class and NEVER writes the catalog —
drift goes to a human via board-api `/inbox`.

## Where it runs

Inside the weekly `search-index-audit` job (Mon 06:15, tony-dell,
`ansible/playbooks/search-index-audit.yml`): the localhost play runs
`catalog-drift.py --json --alert` after the declared-index probes.
Results land in
`reports/ansible-benchmark/search-index-audit/<ts>/summary.yml` under
`catalog_drift` and in ansible output via the "Show catalog drift
findings" task. Catalog drift does NOT fail the audit — it is a
review signal, not a freshness SLO breach (declared-index
stale/missing/error/drift still fails as before).

Ad-hoc: `python3 scripts/search/catalog-drift.py [--json] [--alert]`
from any chaba checkout on a host that can ssh tony-dell + rclone
gdrive: + reach the MDDB planes.

## What counts as drift

Coverage is registry-driven: declared path specs are extracted from
each index's `location:`/`check.path` (tilde-form, `*` = one path
segment — same non-recursive semantics as the audit's dir_glob probe).

| class | discovered | declared side | drift when |
|---|---|---|---|
| bank-harvest-db | `tony-dell:~/bank-harvest/*.db` | file specs | db file unmatched |
| bank-alerts | `~/bank-alerts/*.jsonl` domains | dir_glob/location specs | domain file unmatched |
| bank-alerts-txns | `~/bank-alerts/txns/*.jsonl` | file specs | ANY file unmatched — the parent dir_glob is non-recursive so this subdir always needs its own entry |
| known-store | exact paths (hotmail-meta, yomi db) | index entries | declared file missing |
| gdrive-tree-uncataloged | `gdrive:bank-statements/` recursive tree minus `index/`+`_manifest*` | union of ALL `_manifest*.jsonl` `drive_path` rows | Drive file no manifest catalogs |
| gdrive-manifest-stale | manifest `drive_path` set | Drive tree | manifest row points at missing file |
| mddb-plane | `/v1/stats` on :11023 + :11027 | index `location:`/`check.url` bases | plane serves collections but no entry declares its base URL |

INFO-only legs: per-domain alert→txn-row yield (unparsed-source
tripwire, alias `kbank-legacy`→`kasikorn`), gmail-index file count,
per-plane collection/doc counts, fanout-excluded non-empty collections.

## Alert semantics

`--alert` posts one `/inbox` entry per drift item
(label `catalog-drift`, tags `catalog-drift/search-index/uncataloged-source`,
priority medium; low for unreachable legs). Dedup is a local state file
`~/.local/state/catalog-drift-alerts.json` on the controller keyed by
content signature (class+item+member set) with a 168h repeat window —
the weekly cadence re-files roughly every run, and
`focus-inbox-sweep.py --dedupe` collapses identical entries anyway.
Unreachable probe legs are drift items too (blind spots) but the audit's
own fail path already covers dead hosts.

## When drift fires — the human step

1. Read the inbox entry / `summary.yml → catalog_drift.drift`.
2. Decide: declare the source (add an `indexes:` entry to
   `ssot.search-indexes.yml` — file stores need a `location:`/`check:`
   the coverage matcher sees; a new MDDB plane needs an http-api entry
   with `check.type: http_health`) or exclude it (document why in the
   entry's `note:`/`status:`).
3. Never let the detector write the catalog — single-writer + review.

Known open drift as of 2026-12-19 (filed to inbox by the first --alert
run): `~/bank-alerts/txns/` (13 bank-alert-parse outputs, no declared
index) and MDDB plane `http://100.102.134.91:11027` (21 collections /
~524k docs incl. job-runs + infrastructure-ssot, no registry entry).

## Gotchas

- dir_glob probes are NON-recursive: `~/bank-alerts/*.jsonl` never
  covers `~/bank-alerts/txns/*.jsonl`. Subdir stores need explicit
  entries.
- `_manifest-gmail.jsonl` is a second manifest lane — the gdrive diff
  unions ALL `_manifest*.jsonl`, not just `_manifest.jsonl` (123
  kasikorn PDFs looked uncataloged until the gmail lane was unioned).
- MDDB "declared" is per-PLANE (base URL), not per-collection — the
  `mddb` entry covers "all collections" on :11023 only.
- `--check` runs skip `--alert` (no inbox posts on dry runs), but the
  drift leg itself still executes (`check_mode: no`) so evidence is real.
