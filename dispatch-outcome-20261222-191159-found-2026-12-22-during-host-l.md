# Dispatch outcome — log-shipper-unit-description-keyword-selfmatch (attempt 2)

## What this run did

Attempt 1 (dispatch/20261222-162514-…) implemented the full fix —
`classify()` scores a stripped signal body, `code=killed` joins `oom`,
new DROP signatures (AER correctable, tailscaled open-conn-track), and
remote `GREP_DROP` lifecycle shapes — plus tests and a job doc. It was
deployed fleet-wide but its merge conflicted with `origin/master` on
`scripts/ada/log-shipper.py` because the `UNCHANGED timer-alert` drop
(card timer-sentinel-unchanged-log-spam-host-logs) merged to master in
the meantime.

Tony answered the merge-conflict request: "resolve — let devin resolve
the conflict and land it". This run cherry-picked the attempt-1 commit
(`b6784fba928`) onto current master and resolved the two conflict
hunks by **keeping both sides**:

- `GREP_DROP`: `UNCHANGED timer-alert` retained alongside the new
  `Consumed [0-9.]+s CPU time` and `(Starting|Finished|Reached|
  Deactivated) \S+\.<suffix> - ` remote-drop patterns.
- `DROP`: the `UNCHANGED timer-alert` block retained alongside the new
  `AER: Correctable` / `PCIe Bus Error: severity=Correctable` /
  `open-conn-track: timeout opening` block and the
  `RX_UNIT_PREFIX`/`RX_LIFECYCLE_TRAILER`/`_signal_body` machinery.

Committed as `884bec395f8` on
`dispatch/20261222-191159-found-2026-12-22-during-host-l` and pushed;
`git merge-tree --write-tree origin/master HEAD` produces a clean tree
(no conflicts), so merge-sweep can land it.

## Verification

- `python3 -m unittest tests.ada.test_log_shipper_filters` — 17/17 OK
  on the merged file (lifecycle lines of keyword-named units → None;
  `Failed to start`, `Failed with result`, `code=killed` still classify).
- Spot check through the real `GREP_DROP` regex via `grep -avE`:
  `Finished rika-wx-alert.service - …`, `Consumed … CPU time`, and
  `UNCHANGED timer-alert-…` all drop pre-wire; `Failed to start …` and
  a generic error line survive.
- classify() spot checks: `Finished rika-wx-alert.service - RK600…` →
  None; `Failed to start rika-wx-alert.service` → `failed`;
  `timer-sentinel.service: UNCHANGED timer-alert-foo: result=exit-code`
  → None (both fixes compose); `Main process exited, code=killed` →
  `oom`.
- Installed host copies already carry equivalent code: attempt 1 ran
  `install-log-shipper.sh` on mn01/idc02/tony-dell/tony-omen/idc03, and
  the timer-sentinel card later patched the installed copies surgically
  to add UNCHANGED — i.e. live hosts already run the union this merge
  encodes. con01/idc01 still pending next fleet install (per job doc).

## Files

- `scripts/ada/log-shipper.py` — merged fix (conflict resolved).
- `tests/ada/test_log_shipper_filters.py` — 17-case unittest (new).
- `docs/ssot/jobs/infrastructure/2026-12-22-log-shipper-lifecycle-selfmatch.yml`
  — job doc from attempt 1 (deploy evidence + followups).

spec_coverage:
  - item: "strip ' - <description>' suffix and/or match keywords only against message body before unit trailer"
    status: done
    note: RX_LIFECYCLE_TRAILER + RX_UNIT_PREFIX + _signal_body in classify(); tests prove Finished/Consumed of keyword units no longer ship
  - item: "real failures must keep shipping"
    status: done
    note: Failed to start/result and code=killed still classify failed/oom — verified by unit tests + classify spot checks
  - item: "audit top signatures (kernel AER correctable, tailscaled open-conn-track) as DROP candidates"
    status: done
    note: both added to DROP; AER uncorrectable verified still shipping by test
  - item: "verified by shipper journal delta + spot-check export"
    status: partial
    note: attempt-1 job doc records a 6h idc03 delta (6232→4891 shipped, -22%) and per-kind breakdown; mddb-ops export endpoint was wedged so spot-check export was not possible then — recheck when mddb recovers

lessons:
  - Two cards touching the same classifier block (selfmatch + UNCHANGED timer-alert) merged to master on the same day and conflicted; when resolving, keep BOTH drop sets — installed host copies were already surgically patched to the union, so the merged file must match that union.
  - `git merge-tree --write-tree origin/master HEAD` is a fast clean-merge check before pushing a resolved dispatch branch.
  - tests/ada unittest files run with `python3 -m unittest` — pytest is not installed on mn01.
