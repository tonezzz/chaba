# MDDB storage check + script vs Ansible benchmark (2026-11-24)

Controller: idc02. Read-only on all hosts — probes only; every Ansible run
was a benchmark, no service, DB, or backup was touched. The only writes were
report files under `/tmp/opencode/bench-mddb/`.

## 1. Current MDDB storage state

| Host | / used | / free | Instances (live DB) | Backups |
|------|--------|--------|---------------------|---------|
| idc03 | 81% | 57.5 GiB | mddb 3.56 GiB, mddb-cms 11.67 GiB, **mddb-ops 69.88 GiB** | 3.48 GiB: mddb ×3, **mddb-cms ×1** |
| idc02 | 49% | 149.7 GiB | mddb 7.88 GiB, mddb-embed 3.51 GiB | 2.58 GiB: mddb-embed ×3, mddb-ops ×3 |
| con01 | 51% | 142.8 GiB | mddb-follower 4.03 GiB (dir 12.23 GiB) | none expected (read-only follower) |

All three are above the 15 GiB `/` floor used by the backup guard. Two
things are worth attention:

- **idc03 `mddb-ops` DB is 69.88 GiB.** No SSOT size bar exists for DB
  files; that number crosses only the 50 GiB review threshold chosen for
  this benchmark (history: ops-bank was cut 18.9G → 321M on 2026-10-26).
  Worth a prune/compact review, not an incident.
- **idc03 `mddb-cms` has one `.db.gz` generation** (2026-11-24 02:30).
  Backup policy is `KEEP_COPIES=3`. There is also a 844M uncompressed
  `mddb-cms-20261124-0426.db` from 04:28 — likely an in-flight/fallback
  copy, and the retention glob (`*-2*.db.gz`) does not count it. Check
  whether the 02:30 native backup failed over to filecopy again.

## 2. Benchmark A — disk headroom (existing tools, no new code)

Same three MDDB hosts, instantaneous probe + verdict:

| Method | Wall time | Verdicts |
|--------|-----------|----------|
| `scripts/ada/disk-trend-watch.py` probe + `judge()` (sandboxed, no writes) | **2.76 s** | con01 ok, idc02 ok, idc03 ok |
| `ansible/playbooks/disk-headroom.yml --check --diff` | **15.62 s** | identical |
| `disk-headroom.yml` without `--check` | 14.73 s | identical |

The script's `judge()` already enforces the SSOT `max_root_disk_percent`
and 15 GiB floor; the note in `infra/storage-test-results.md` saying it
uses only a flat 90% is stale.

## 3. Benchmark B — MDDB storage check (new equivalent implementations)

Both sides probe the same payload (data dirs, `mddb.db` sizes, backup
generations) and evaluate the same rules: 15 GiB floor, 80 GiB backup-dir
cap, >=2 generations as drift bar, 30 h max backup age, 50 GiB DB review
threshold (benchmark-only, not SSOT).

| Method | Wall time | Verdicts |
|--------|-----------|----------|
| Script: parallel `ssh` probes + local Python evaluation | **3.02 s** | con01 ok, idc02 ok, idc03 drift |
| Ansible: `ansible.builtin.script` probes + local template reports | **10.04 s** | identical, identical findings |

idc03 drift findings were byte-identical:

```
[warn] mddb-ops db 69.9 GiB > 50 GiB review threshold
[warn] mddb-cms has only 1 backup generation(s) (want >=2)
```

## Takeaway

Script orchestration is ~3–5× faster at this fleet size (3 hosts): the
Ansible cost is per-host connection/fork overhead plus controller-side
report rendering, not probe time. Ansible buys a single inventory-driven
entry point, `--limit`/`--check` ergonomics, and per-host evidence files;
the script wins for a quick local peek or a tight timer. For 3 hosts the
gap is seconds and either is fine; it would matter if this ran every
minute or scaled to dozens of hosts.

## Artifacts

`/tmp/opencode/bench-mddb/`: `mddb_probe.py`, `script_mddb_probe.py`,
`script_disk_probe.py`, `audit-mddb-storage.yml`,
`templates/mddb-storage.j2`, JSON/log outputs and per-host reports.
No changes were made to the chaba repository for this benchmark.
