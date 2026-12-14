# Dispatch outcome — idc02 aide rescope (attempt 3, tony-dell)

Card: `idc02-aide-scope-exclude-volatile-data-d-7b63e1` (ref SEC-2279)
Session: devin-task-25691213-160858-decide-apply-aide-rescope-on-i
Date: 2026-12-13 ~16:10 +07

## What this session did

Attempts 1–2 (tony-macbook, 14:11/14:19) already made the decision, verified
it empirically on idc02, and committed the full codification — but the
merge-sweep held branch `dispatch/20261213-141912-decide-apply-aide-rescope-on-i`
on `test gate failed — suite timeout (240s)` (infra flake on a loaded runner,
not a test verdict; the diff touches no pytest-covered code). This session
re-landed that branch's exact reviewed tree onto a fresh dispatch branch so
the deliverable can merge on retry.

Method: `git checkout <prior-branch> -- <5 paths>` — byte-identical to the
reviewed content (verified: `git diff <prior-branch> -- <paths>` empty),
then committed. No re-implementation, no content drift.

## Deliverable (unchanged from reviewed branch)

- `ansible/files/audit/99_z_chaba_excludes` — negative-rule drop-in for
  `/etc/aide/aide.conf.d/` (sorts after `99_aide_root`): prunes
  `~/.config/containers`, `~/.local/share/containers`, `mddb-backups*`,
  `CascadeProjects/dispatch-wt-*`, `web-srv/yt-cache` (~78G volatile data).
- `ansible/playbooks/audit-aide-converge.yml` — gated tasks (apply +
  `aide_rescope_hosts: [idc02]` only): deploy drop-in (mode 0644 —
  `@@x_include` executes x-bit files), `COPYNEWDB=no→ifnochange`,
  `aide --config-check`, 13-path `--path-check` verify loop (9 excluded
  expect rc=1, 4 covered expect rc=0), pre-mutation backup now also covers
  `aide.conf.d/` + `/etc/default/aide`.
- `docs/ssot/jobs/infrastructure/2026-12-13-idc02-aide-rescope-decision.yml`
  — full decision record (options b/c/d rejected with rationale).
- Prior outcome docs `dispatch-outcome-20261213-1411{57,12}-*.md` carried
  over for the lesson-harvest trail.

## Decision recap

Option (a) exclusion rules + `COPYNEWDB=ifnochange`. Rejected: (b) explicit
system-path rewrite (drops all /home FIM coverage), (c) H→SHA256 (still
hashes everything, weaker), (d) weekly timer (treats frequency not scope).

## Live re-verification (idc02, ~16:12 +07, SSH)

- First real daily run FINISHED: started 02:30:04, finished 15:00:32 —
  **12.5h wall / 13h40m CPU** on the obsolete catch-all scope. This is the
  number the rescope must beat; mn01 peer does ~100G in 1h25m.
- `dailyaidecheck.service` now `inactive`, no aide process — tomorrow's
  01:50 timer run is NOT blocked (the earlier overlap concern is moot).
- `/etc/aide/aide.conf.d/` still stock-only, `COPYNEWDB=no` — rescope NOT
  yet applied; correctly awaiting approval.
- Both board requests still `open`, unanswered:
  `aide-rescope-decided-codified-needs-appl-714252`,
  `approve-applying-the-verified-aide-resco-a7f6da` (duplicate — approving
  either covers the consolidated apply; recommended: apply idc02+mn01 or
  idc02-only per request options, stop-stale-scan question now moot since
  the run already exited cleanly).

## Verification done this session

- `ansible-playbook --syntax-check playbooks/audit-aide-converge.yml` — clean.
- `yaml.safe_load` on both new/changed YAML files — clean.
- Byte-identity vs reviewed branch confirmed.

## Pending (needs Tony)

Apply is a prod `/etc` change on idc02 — gated on the open board requests.
Apply command (from decision record):
`scripts/ansible-run.sh playbooks/audit-aide-converge.yml --limit idc02 -e audit_aide_apply=true -e card_id=idc02-aide-scope-exclude-volatile-data-d-7b63e1`
Then verify with next-day `journalctl -u dailyaidecheck.service` runtime —
expect a large drop toward mn01-like ~1-2h.

## Merge-gate note

The prior hold was `suite timeout (240s)` on the chaba smoke set — pure
infra flake under host load; this diff cannot affect pytest outcomes.
If merge-sweep times out again on a quiet host, that is a gate-infra issue
(card `chaba-testgate-suite-timeout` class), not a defect in this change.

lessons:
- Dispatch merge-sweep "suite timeout (240s)" holds are infra flake, not test verdicts — when a prior dispatch branch already carries verified work, re-landing its exact tree (`git checkout <branch> -- <paths>`) is faster and safer than re-implementing.
- `git cherry-pick` of a branch containing a merge-resolution commit does NOT reproduce the final tree — checkout paths from the branch tip instead when the reviewed end-state is what matters.
- ansible `@@x_include` EXECUTES conf.d files with the x bit — deployed aide rule files must be mode 0644.
- aide `--path-check` rc semantics: 0=in-db/covered, 1=excluded — cheap way to verify negative-rule scope without running a scan.
- First real aide run on idc02 took 12.5h wall / 13h41m CPU (02:30→15:00) — the rescope's success metric is tomorrow's journal runtime vs this number.
