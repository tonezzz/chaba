# Dispatch outcome — idc02 aide rescope decision + codification

Card: `idc02-aide-scope-exclude-volatile-data-d-7b63e1` (ref SEC-2279)
Date: 2026-12-13 · Host: tony-macbook (dispatch worktree)

## What was done

**Decision: option (a) — last-match-wins exclusion rules — plus
`COPYNEWDB=ifnochange`.** Options (b) replace-catch-all, (c) H→SHA256 and
(d) weekly timer were rejected with reasons recorded in
`docs/ssot/jobs/infrastructure/2026-12-13-idc02-aide-rescope-decision.yml`.

**Codified (this worktree, on dispatch branch):**

- `ansible/files/audit/99_z_chaba_excludes` — new aide.conf.d drop-in
  (deployed name sorts after `99_aide_root`; mode 0644 because
  `@@x_include` executes x-bit files). Negative rules prune these
  subtrees entirely (no stat/hash walk):
  `~/.config/containers`, `~/.local/share/containers`,
  `~/mddb-backups*`, `~/CascadeProjects/dispatch-wt*`,
  `~/web-srv/yt-cache`.
- `ansible/playbooks/audit-aide-converge.yml` — 5 new tasks behind the
  existing `audit_aide_apply=true` + `card_id` gate, additionally gated
  on `aide_rescope_hosts: [idc02]` so mn01 is untouched: deploy file,
  `COPYNEWDB=no→ifnochange` via lineinfile, `aide --config-check`, and a
  `--path-check` verify loop (9 excluded paths expect rc=1, 4 covered
  paths expect rc=0).

## Verification already done (read-only / dry-run)

- **On-host rule validation before touching /etc**: copied
  `/etc/aide/aide.conf.d` to `/tmp/aide-test.d` on idc02, added the new
  file, pointed a sed'd copy of `aide.conf` at it.
  `aide -c /tmp/aide-test.conf -D` → rc=0. `--path-check` results: all 5
  exclusion targets + children → rc=1 (incl. the 19.5G live
  `mddb-embed/data/mddb.db`); covered paths → rc=0
  (`xconfig/containers` proves `\\.` escaping doesn't overmatch;
  `CascadeProjects/chaba`, `/etc/hostname`, `yt-corpus`, `mddb-bench`
  all still covered).
- **Ansible plan**: `--check --diff -e audit_aide_apply=true -e
  card_id=… --limit idc02` → changed=2 (file deploy + COPYNEWDB line),
  0 failed, 0 unreachable. Drift report: `99_z_chaba_excludes=absent`,
  `COPYNEWDB=no`.

## Pending: apply approval

Board request `aide-rescope-decided-codified-needs-appl-714252` raised
on the card. Apply command (from a checkout containing this change,
controller tony-macbook or tony-dell):

```
scripts/ansible-run.sh playbooks/audit-aide-converge.yml --limit idc02 \
  -e audit_aide_apply=true \
  -e card_id=idc02-aide-scope-exclude-volatile-data-d-7b63e1
```

**Important**: idc02's in-flight run (PID 538732, started 02:30, still
active at 14:20+ = ~11h50m @ ~110% CPU) will still be running at
tomorrow's 01:50–03:50 timer window — the oneshot service can't start a
second instance, so the card's "verify with next-day journal runtime"
would be silently skipped. Recommended option includes
`systemctl stop dailyaidecheck.service` on idc02 at apply time (safe:
`aide --update` only writes `aide.db.new` at end; baseline untouched;
tomorrow's run re-scans with the new scope anyway).

Post-apply verification: playbook's own config-check + path-check loop,
then `journalctl -u dailyaidecheck.service` next day — expect runtime to
drop from 11h50m+ toward mn01-like ~1–2h.

## Rollback

`rm /etc/aide/aide.conf.d/99_z_chaba_excludes` +
`sed -i 's/^COPYNEWDB=ifnochange/COPYNEWDB=no/' /etc/default/aide`
(playbook also takes a timestamped `/etc/audit-aide-backup-<ts>` copy
before mutating).

lessons:
- aide `!<regex>` negative rules prune whole subtrees — children of
  matching directories are ignored, so one line removes the entire
  stat/hash walk. Verify with `aide -c conf -p f|d:/abs/path`
  (rc 0 = in-db, 1 = excluded) — no scan needed.
- `@@x_include` EXECUTES conf.d files with the x bit — rule files must
  deploy mode 0644.
- In aide.conf, `\\` unescapes to `\` before regex — write `\\.` for a
  literal dot in paths like `.config`.
- conf.d filenames must match `^[a-zA-Z0-9_-]+$` (no dots); sorting
  after `99_aide_root` keeps the `/ 0 Full` catch-all last.
- A still-running oneshot service silently swallows the next timer
  trigger — when verifying "next scheduled run", check whether the
  previous instance is still active first.
