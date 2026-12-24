# Dispatch outcome — decide + apply aide rescope on idc02

Card: `idc02-aide-scope-exclude-volatile-data-d-7b63e1` (ref SEC-2279)
Date: 2026-12-13 · Runner: tony-macbook · Attempt 2 (attempt 1 = parallel
dispatch 141157, which DID deliver — see consolidation below)

## What was decided

**Option (a)** — negative-rule drop-in
`/etc/aide/aide.conf.d/99_z_chaba_excludes` (sorts after `99_aide_root`)
plus `COPYNEWDB=ifnochange` in `/etc/default/aide`, scoped to idc02.

Rejected: (b) explicit system-path rewrite — drops /home FIM coverage,
same exclusions needed anyway; (c) Checksums H→SHA256 — `H` is actually
**11 checksum algorithms** + xattrs/acl/caps/selinux per file (confirmed
via `--path-check` attr dump); good second-stage lever after the baseline
stabilizes, not bundled; (d) weekly timer — treats frequency not scope,
weakens FIM 7x.

## Verification performed (all read-only, on idc02, pre-apply)

- Built `/tmp/aide-ruletest/aide-real.conf` = live `/etc/aide/aide.conf`
  with db paths repointed to /tmp + candidate rules appended.
- `aide --init` on a synthetic tree → produced db containing ONLY
  non-excluded paths (end-to-end subtree-pruning proof, not just
  per-path regex match).
- `aide --path-check=f:<path>` on REAL paths: all 5 volatile classes →
  `negative rule`; `/etc/passwd`, `/usr/bin/python3`, `/home/tony/.bashrc`,
  `CascadeProjects/chaba`, `web-srv/yt-corpus` → `selective rule` (kept).
- AIDE semantics confirmed from `man aide.conf` + empirically: deepest-match
  tree + first-match-in-node (the audit doc's "last-match-wins" phrasing
  was imprecise; conclusion unaffected). Negative rules are bare
  `!<regex>` with implicit `^`; `\\.` = literal dot; unanchored-end
  prefixes exclude dir + all descendants.
- ansible report-mode run clean on mn01+idc02; `--check --diff` apply on
  idc02: exactly 2 changes (drop-in deploy + COPYNEWDB flip), 0 failed.

## Duplicate-dispatch consolidation

Two dispatches ran this card ~8 min apart. 141157 committed first
(14:21) with `99_z_chaba_excludes` + idc02-scoped gated tasks + a
13-path rc-based verify loop. I merged its branch into mine and kept its
implementation (spec says "on idc02" — their `aide_rescope_hosts` gate is
correct). Kept from my run: extended pre-mutation backup to cover
`aide.conf.d/` + `/etc/default/aide` (their apply mutates both), the
`--init` db-level verification, and the 11-checksum detail. Job doc is
their file + a `consolidation:` section. Two open board requests are
duplicates — approving either covers the consolidated apply.

## Result / state

- **Codified, NOT applied** — prod change gated on Tony's approval per
  card spec. Board request raised (two duplicate requests open; my
  comms explains they are equivalent).
- Apply command (post-approval):
  `cd ansible && ansible-playbook playbooks/audit-aide-converge.yml
   --limit idc02 -e audit_aide_apply=true
   -e card_id=idc02-aide-scope-exclude-volatile-data-d-7b63e1`
  (or `scripts/ansible-run.sh` wrapper per the other dispatch's doc).
- Playbook self-verifies post-apply: `--config-check` + a 13-path
  `--path-check` loop (9 excluded expect rc=1, 4 covered expect rc=0).
- **Stale scan warning (both dispatches caught this):** the 02:30 run
  (was PID 538732, 13h+/110% CPU on obsolete scope) must be stopped or it
  will still be running at tomorrow's 01:50–03:50 timer window — the
  oneshot service can't start a second instance, so the verification
  run would be silently skipped. Included in the approval ask.
- Verify after apply: next-day `journalctl -u dailyaidecheck.service`
  runtime (expect large drop from 8.5–13h); first report shows excluded
  paths as `removed` once (expected migration noise vs frozen baseline).

## Files changed (this branch, consolidated)

- `ansible/files/audit/99_z_chaba_excludes` — the exclusion drop-in
- `ansible/playbooks/audit-aide-converge.yml` — report drift + gated
  apply tasks + verify loop; backup extended to aide.conf.d +
  /etc/default/aide
- `docs/ssot/jobs/infrastructure/2026-12-13-idc02-aide-rescope-decision.yml`
  — decision record + consolidation note
- `dispatch-outcome-20261213-141157-...md` — arrived via merge (theirs)

## How to verify

1. `cd ansible && ansible-playbook playbooks/audit-aide-converge.yml`
   → drift report shows `99_z_chaba_excludes=absent COPYNEWDB=no`.
2. Post-approval apply per command above; playbook asserts verify.
3. Next-day journal runtime on idc02.

lessons:
- Two dispatches can land on the same card minutes apart — check
  `git branch -a | grep dispatch/` and sibling `dispatch-wt-*` dirs for a
  parallel implementation BEFORE writing the same deliverable; merge the
  sibling branch and keep additive pieces rather than racing merges.
- aide `--path-check=FILE_TYPE:PATH` + `-D/--config-check` give a full
  read-only verify loop for conf.d changes — no scan, no db needed.
- The pre-mutation backup in audit-aide-converge.yml originally covered
  only aide.conf + audit rules.d — any new mutation surface
  (aide.conf.d/, /etc/default/aide) must be added to it explicitly.
- A still-running oneshot service blocks the next timer elapse silently —
  flag in-flight jobs when a config change's verification depends on the
  next scheduled run.
