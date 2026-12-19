# quadlet-catalog-audit.service on idc03 — failure investigation

Date: 2026-12-19 · Card: timer-alert-idc03-quadlet-catalog-audit · Host: idc03

## Card's stated failure (12-11 08:34, result=exit-code)

The 12-11 journal entries have rotated out of the user journal
(`journalctl --user -u quadlet-catalog-audit.service` on idc03 only
reaches back to 2026-12-18). However `~/var/chaba/reports/job-runs.jsonl`
shows the unit failed with `rc=1 / exit-code` **every day since
2026-12-11** (12-11,12,13,14,15,16,18,19 — 12-17 has no run recorded),
and the surviving 12-18/12-19 journal captures show the identical
traceback, so the 12-11 failure is the same bug.

## Root cause

`scripts/ops/quadlet-catalog-audit.py` — a one-line omission in the
summary print loop.

Commit `f8a9b3fd500` (2026-12-10 10:11 +07, "conformance: kill quadlet
basename collisions on idc03 + guard playbook/audit", OPS-2145 work)
added a second pseudo-host to the `report` dict:

```python
report["__repo_collisions__"] = {"COLLISION": coll}
```

The dedup/inbox logic was updated to exclude both pseudo-hosts
(`h not in ("__repo_mirror__", "__repo_collisions__")`), but the human
summary loop above it only skips `__repo_mirror__`:

```python
for h, v in report.items():
    if h == "__repo_mirror__":
        continue
    ...
    total_u += len(v["UNKNOWN"])   # KeyError: 'UNKNOWN'
```

`__repo_collisions__` carries only a `COLLISION` key, so
`v["UNKNOWN"]` raises `KeyError: 'UNKNOWN'` at line 193 after all six
real hosts have been audited and printed. The audit work itself
completes; the process exits 1 at the reporting stage.

Journal evidence (idc03, 2026-12-19 08:31:54 +07):

```
quadlet-catalog-audit 2026-12-19T08:31:54
  idc02: match=20 drift=0 UNKNOWN=0
  idc03: match=18 drift=1 UNKNOWN=0
      ~ ada-scenario-smoke (14 diff-lines ...)
  con01: match=10 drift=0 UNKNOWN=0
  tony-dell: match=8 drift=0 UNKNOWN=0
  tony-omen: match=7 drift=4 UNKNOWN=0
      ~ tei-embed-bge-m3 ... (4 drifts)
  mn01: match=4 drift=1 UNKNOWN=0
Traceback ...
  File ".../scripts/ops/quadlet-catalog-audit.py", line 193, in main
    total_u += len(v["UNKNOWN"]); total_d += len(v["DRIFT"])
KeyError: 'UNKNOWN'
```

Timeline fit: the commit landed 12-10 10:11; the timer fires ~08:31
daily, so the first post-commit run was **12-11 08:33→08:34** — exactly
the run the card cites. Failures have recurred daily since.

## Fix

Skip `__repo_collisions__` in the summary loop alongside
`__repo_mirror__` (one-line change in this dispatch branch). The
collision set is still computed, still compared/deduped into state,
and still reported via the `COLLISION` totals line and inbox notes —
only the per-host match/drift/UNKNOWN row is skipped, as intended.

Note: the unit executes the script from `~/CascadeProjects/chaba-tony-dell`
on idc03 — the served checkout there, kept current by kanban-commit's
git-safe-pull — so the fix reaches the host automatically once merged to
master; no unit reinstall or manual sync needed.

## Verify

- `python3 -m py_compile scripts/ops/quadlet-catalog-audit.py`
- Next scheduled run (daily ~08:31 +07 on idc03) should log
  `TOTAL unknown=… drift=… mirror-diverged=… collisions=…` and exit 0,
  or at minimum no longer traceback at line 193.
- `journalctl --user -u quadlet-catalog-audit.service` on idc03 after
  the next fire; `job-runs.jsonl` should show `rc: 0`.
