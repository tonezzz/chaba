# Dispatch outcome — ssot-audit-hosts-yml-declare-earlyoom-se-09d0af

Card: `ssot-audit-hosts-yml-declare-earlyoom-se-09d0af`
Branch: `dispatch/20261230-165655-conformance-sweep-2026-12-13-e`
Commit: `acaffd7a3f8` — "ssot.audit.hosts: declare earlyoom.service on
  tony-dell/tony-omen/mn01/idc02" (1 file, +46)

## What changed

`docs/ssot/infrastructure/ssot.audit.hosts.yml` `expected_services` gained an
`earlyoom.service` entry (`type: service`, `scope: system`,
`expected_state: active`, `critical: false`) on every host verified running it:

- **tony-dell** — note carries `EARLYOOM_ARGS='-r 3600 --avoid
  '(^|/)(devin-desktop|devin)$''` (OPS-1603 /
  card tony-dell-devin-earlyoom-startup-fix).
- **tony-omen** — `EARLYOOM_ARGS='-r 3600'`, no exemptions.
- **mn01** — `EARLYOOM_ARGS='-r 3600'`, no exemptions; note records the
  2026-11-25 earlyoom-kills analysis (exemptions relocate kills; mn01 still
  has zero swap so earlyoom's swap arm stays permanently true). The `-m 5`
  threshold from that job doc was only a request *option* — live
  `/etc/default/earlyoom` confirms `-r 3600` was what actually shipped.
- **idc02** — note carries `EARLYOOM_ARGS='-r 3600 --avoid '(^|/)(jev)$''`
  (OPS-1516) plus the earlyoom-deploy.yml warning that a blind re-run strips
  the `--avoid`.

idc03 already had the entry (OPS-1782) — untouched.

## Hosts checked and deliberately NOT declared

Verified live via ssh from mn01 (2026-12-30 ~17:00 +07):

- **con01** — `earlyoom.service` unit does not exist; package not installed.
- **macbook** (tony-macbook) — unit does not exist; not installed.
- **kk-mac** — macOS/launchd host, no systemd; ssh unreachable from mn01
  anyway (not in fleet ssh config).
- **chaba-phone** — phone, `expected_services: []` already.
- **michael-ha** — HAOS, no systemctl (host-loads probe only, not in
  audit-hosts.py HOSTS).
- **idc01** — retired, `expected_services: []`.

## Verification

- `python3 -c "import yaml; yaml.safe_load(...)"` — YAML parses.
- Pre-commit SSOT validation + ssot-optimize gate: passed.
- `python3 scripts/audit-hosts.py` dry-runs against live hosts (reports in
  /tmp/audit-out/, not committed):
  - `--host mn01 --no-ssh` → **no earlyoom delta** (other pre-existing
    deltas unrelated: mha-state-push missing, icloud-mcp unexpected, etc.)
  - `--host tony-dell` → **no earlyoom delta**
  - `--host tony-omen` → **no earlyoom delta**
  - `--host idc02` → **no earlyoom delta**
- Live args re-verified per host via `grep EARLYOOM_ARGS
  /etc/default/earlyoom` + `systemctl is-active earlyoom.service` before
  writing each note.

## spec_coverage

- item: "expected_services gains an earlyoom.service entry (scope: system,
  expected_state: active) on every host confirmed running it"
  status: done
  note: "4 hosts declared (tony-dell, tony-omen, mn01, idc02) + idc03
  pre-existing; con01/macbook verified NOT running it (unit absent),
  kk-mac/chaba-phone/michael-ha/idc01 out of audit scope."
- item: "note carrying the host's EARLYOOM_ARGS exemptions"
  status: done
  note: "tony-dell --avoid devin-desktop|devin (OPS-1603), idc02 --avoid jev
  (OPS-1516), omen/mn01 bare -r 3600 — all match live
  /etc/default/earlyoom."
- item: "verify with the audit/dry-run that no host flags"
  status: done
  note: "audit-hosts.py run against all four hosts; zero earlyoom deltas.
  Remaining deltas are pre-existing and unrelated."
- item: "Keep critical:false (matches idc03)"
  status: done

lessons:
- mn01's "earlyoom -m 5" was a request *option*, never applied — live
  /etc/default/earlyoom is the source of truth for EARLYOOM_ARGS notes, not
  the jobs/ doc that proposed it.
- con01 and macbook look like fleet Linux hosts but have NO earlyoom
  installed — "every host runs earlyoom" in the playbook header is
  aspirational, not census-accurate; verify per-host before declaring.
- Flow-style `{name: ..., note: "..."}` entries in ssot.audit.hosts.yml
  accept the same fields as block style — used for omen/idc02 to match
  neighboring census entries.
