# dispatch-outcome — ops-data-quality-audit (2026-12-19)

Task: turn Tony's 2026-12-19 manual data scan into a stable recurring,
read-only data-quality audit over `docs/ssot/generated/data-assets.yml`,
with an ansible actuator (disk-remediate.yml contract), weekly schedule,
and fingerprint-deduped escalation. Worktree-only; no push/deploy.

## What changed

- `scripts/data-quality-audit.py` (new, ~880 lines, stdlib csv — pandas
  permitted but not needed): audits every cataloged
  store ON its host. Inventory = `data-assets.yml` host/kind/path; check
  params = new `docs/ssot/infrastructure/ssot.data-quality.yml` (columns,
  date fields, `max_gap_days`, `freshness_max_age_*`, `structural_gaps`,
  `known_stale`, per-member glob specs for dir stores). Checks: freshness vs
  cadence+grace, completeness gaps > threshold, integrity (dup dates, null
  key fields, non-positive prices, monotonic order, unparseable rows),
  schema columns. CSV/JSONL/SQLite + dir member expansion. Report mode is
  default; `--apply` posts NEW fingerprint-deduped findings as one comment
  on card `ops-data-quality-audit` + one `/inbox` entry for non-freshness
  errors; state at `~/.local/state/data-quality-audit/state.json`; resolved
  scoped to audited datasets. No auto-repair.
- `ansible/playbooks/data-quality-audit.yml` (new): report-only default;
  `-e data_quality_apply=true` for apply; apply asserts `--limit`; runs
  under `--check` (report still generated, `--apply` withheld);
  `data_quality_audit` inventory group added (tony-dell, idc03, idc02,
  tony-macbook); resolves idc03 served checkout when tooling exists there.
- `docs/ssot/infrastructure/ssot.jobs.yml`: `data-quality-audit` declared on
  tony_dell/idc03/macbook — Sun 06:20/06:25/06:30 +07, Persistent, 15m,
  emit_run, condition_path guard. `scripts/render-jobs.py` FLEET_SHARED_IDS
  += `data-quality-audit`; `systemd/generated/<host>/data-quality-audit.
  {service,timer}` rendered ×3; `docs/ssot/generated/jobs.<host>.yml`
  regenerated for the three hosts.
- `docs/ssot/jobs/ops/2026-12-19-data-quality-audit.yml`: job trail with
  acceptance evidence, first-run findings, and lessons.

## Result / verification

- Acceptance (manual-scan reproduction): `set100.csv` reports the exact
  `2005-10-14..2005-12-13` 60d gap classified `structural:true` (SET100
  index base 2005-04-30 verified vs set.or.th — launch-backfill, not a
  harvest hole); `set50.csv` 482d `2004-06-17..2005-10-12` vendor boundary
  likewise structural; freshness ages per series. 10 gold-lab datasets ok,
  0 findings on the tier copy.
- Live playbook `--check --limit` on all four hosts (script+spec+catalog
  staged to `/tmp/dqa` pre-merge): tony-dell 30 stores, idc03 16, idc02 2,
  macbook 2 — 0 unreachable / 0 failed. Reports land in each host's
  `~/.local/state/data-quality-audit/reports/`.
- Apply+dedupe proven earlier against a mock board endpoint: first apply
  posted one `/comment` + one `/inbox`; immediate second run `new:0`,
  `posted:{comment:false,inbox:false}`.
- `render-jobs.py --check` OK (551 jobs); playbook `--syntax-check` clean;
  all touched YAML parses.

## Real findings the first full-host runs surfaced (dedupe → each posts once)

- idc03 `news-candidates-pool`: 1 unparseable JSONL line + 3 duplicate `cid`s.
- idc03 `moc-trade-monthly`: catalog path missing — `fetch_moc_trade.py`
  exists but no `moc_trade_monthly.csv` anywhere; producer never ran or
  catalog guessed the name.
- idc03 `fdi-set-stocks:GIFT.csv`: stale 726d — delisted ticker; each future
  delisting will post once (signal, gap checks stay off for these panels).
- tony-dell `disc--gold-eval-forecast-backtests-qc-date-tony_dell`: catalog
  path is a literal `~/gold-eval/forecast/backtests/qc/$(date` — the
  data-asset-catalog generator captured an unexpanded shell fragment.
  Catalog-generator bug; worth a follow-up card.
- tony-dell `gold-watch-state`/`gold-tg-report-state`: 10h stale on Saturday
  — market-hours-only producers (self-skip when GC=F bars stale >3h);
  spec `freshness_max_age_hours:120` covers weekends+TH holidays.

## Not done / install note

Card has no `done_when`/`auto_done_when` install checks, but per job-card
rules 'merged' is not 'installed': timers are declared + units generated in
this worktree only. Install path post-merge: `chaba-repo-sync` lands
`scripts/data-quality-audit.py` + spec on each host (condition_path guards
until then), `jobs-units-converge` installs the timers, first fire Sunday
06:20/06:25/06:30 +07. Live verification used `/tmp/dqa` staging +
`-e data_quality_repo=` override so no live checkout was touched.

## How to verify

```
ansible-playbook -i inventory/hosts.yml playbooks/data-quality-audit.yml \
  --check --diff --limit tony-dell        # report-only
ansible-playbook -i inventory/hosts.yml playbooks/data-quality-audit.yml \
  --limit idc03 -e data_quality_apply=true  # posts NEW findings only
python3 scripts/render-jobs.py --check
# per-host report: ~/.local/state/data-quality-audit/reports/latest.json
```

lessons:
- posixpath/os.path has NO lstat — use os.lstat; dir-walk paths only get
  exercised by dir-kind stores, not CSV-subset tests.
- kind:db mixes local sqlite AND remote endpoints — collection:name@plane
  needs a URI-scheme check, not a kind skip, or mddb collections report as
  missing datasets.
- market-hours producers (self-skip on closed market) need wide freshness
  bounds in spec or every weekend files a stale finding.
- the OPS-1731 catalog has artifacts (literal '$(date' path) — audit flags
  them correctly; catalog generator needs a path-sanity filter.
- render-jobs-catalog.py rewrites ALL host catalogs — unrelated manifest
  drift rides along; commit only the files your change touches.
