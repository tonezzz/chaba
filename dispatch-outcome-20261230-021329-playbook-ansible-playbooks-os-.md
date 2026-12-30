# Dispatch outcome — os-update-scheduled-cadence-20261222

## Summary

The card is a cadence *decision* card and no decision is on file (checked card
comms, `requests:`, and `$TASK_DIR/answers.jsonl` — all empty of an answer).
Auto-applying a fleet `apt dist-upgrade` on a timer is a production policy gate,
so per the spec-gathering duty I did not pick silently. I gathered the concrete
facts, posted a triage comment, and raised board request
`os-update-yml-cadence-pick-the-declared-635100` with three options and a
recommendation (keep manual-only). Session parked via `$TASK_DIR/needs-input.txt`.

## Facts verified (for whoever implements the chosen option)

- Playbook: `ansible/playbooks/os-update.yml` — targets `all:!macos:!disabled:!phones`,
  noninteractive `apt upgrade: dist` + autoremove --purge, conffile keep-old,
  post-apply integrity gate (`dpkg --audit`, `apt-get check`, upgradable count),
  stamps `/var/lib/chaba/os-update-last` for OPS-2974 fleet-status vitals.
  NEVER reboots — reboot reporting only, as the card requires.
- Canonical controller: `tony_dell` — system ansible-core 2.20 at `/usr/bin`,
  `scripts/ansible-run.sh` is the entrypoint (ledger + card comment support via
  `-e card_id=`). Precedent job: `mddb-ops-compact` runs
  `scripts/ansible-run.sh playbooks/mddb-ops-maintenance.yml ...` from
  `host: tony_dell` in ssot.jobs.yml (~line 945).
- Job declaration path: add entry to `docs/ssot/infrastructure/ssot.jobs.yml`,
  then `python3 scripts/render-jobs.py --host <key> --ids <id> --install`
  (remote install: scp `scripts/render-jobs.py` + `ssot.jobs.yml` to
  `/tmp/render-jobs/{scripts,docs/ssot/infrastructure}/` and run over ssh —
  per KNOWN_PITFALLS). Committing the rendered `systemd/generated/<host>/<id>.timer|.service`
  pair in the same commit is required or jobs-render-drift.py goes red.
- OPS-2974 already surfaces upgradable backlog + reboot-required continuously
  in fleet-status memory renders — option (b)'s "report-only visibility" half
  is effectively delivered; only "files a card when backlog >N" would be new.

## Ready-to-use job entry (option a — monthly auto-apply, if Tony picks it)

```yaml
- id: os-update-fleet
  name: Fleet apt dist-upgrade — monthly os-update.yml run (reboot report-only)
  host: tony_dell
  dispatch: systemd
  emit_run: true
  on_calendar: 'Sun *-*-1..7 03:00:00'
  persistent: true
  timeout: 2h
  exec: /usr/bin/bash %h/CascadeProjects/chaba/scripts/ansible-run.sh playbooks/os-update.yml -e card_id=os-update-scheduled-cadence-20261222
  note: >-
    Card os-update-scheduled-cadence-20261222 option (a). Monthly first-Sunday
    03:00 fleet dist-upgrade via the canonical ansible-run.sh entrypoint;
    playbook self-verifies (dpkg --audit / apt-get check) and NEVER reboots —
    reboot-required stays a separate gated decision surfaced by OPS-2974 vitals.
    ansible-run ledger posts a board comment to the card each run.
```

(For option b, same shape with weekly `Sun *-*-* 04:00` and a `--check`-style or
backlog-count exec plus card-filing logic — needs a threshold N decision too.
For option c, no job; close the card as decided-manual.)

## spec_coverage

```yaml
spec_coverage:
  - item: "Decide cadence for os-update.yml (scheduled fleet dist-upgrade vs manual-only)"
    status: not-done
    note: "Decision escalated to Tony via board request os-update-yml-cadence-pick-the-declared-635100 — auto-apply on prod is a policy gate; no answer on file."
  - item: "Declared job in docs/ssot/infrastructure/ssot.jobs.yml + render-jobs.py --install"
    status: not-done
    note: "Blocked on the cadence answer — installing a monthly dist-upgrade timer vs a report-only job vs no job are materially different. Ready-to-paste entry drafted above."
  - item: "Reboot stays a separate gated decision either way"
    status: done
    note: "os-update.yml never reboots (verify tasks only report /var/run/reboot-required); any future job inherits that — no action needed."
```

## Lessons

- Decision cards ("Decide X") queued to dispatch still need an on-file answer before implementing — check `requests:`/answers.jsonl first; auto-applying fleet upgrades unattended is a real gate, escalate via /request with options+suggested.
- ansible-run.sh ledger + `-e card_id=` gives scheduled ansible jobs free board-api run comments — reuse the mddb-ops-compact job shape for any future playbook-on-timer.
- Remote render-jobs --install pattern confirmed in KNOWN_PITFALLS: scp render-jobs.py + ssot.jobs.yml preserving repo layout to /tmp/render-jobs/, run `--host <key> --ids <csv> --install` over ssh; commit generated units in the same commit.
