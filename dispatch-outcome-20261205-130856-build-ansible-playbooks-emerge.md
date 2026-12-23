# Dispatch outcome — emergency-brake playbook (manual per-host panic lever)

## What changed

- `ansible/playbooks/emergency-brake.yml` (new, ~430 lines) — MANUAL-ONLY
  panic lever for saturated/wedged hosts. Never scheduled, never in
  converge-check `CONVERGES`. Runs only via explicit
  `ansible-playbook playbooks/emergency-brake.yml --limit <host>
  -e brake_mode=<mode>` (a matching `--tags <mode>` also selects it via
  `ansible_run_tags`).
- `ansible/README.md` — playbook index entry.
- `docs/ssot/jobs/infrastructure/2026-12-05-emergency-brake-playbook.yml`
  — job trail: decision, verification evidence, rollback, lessons.

## Design

Reuses OPS-1726 classes: the playbook calls
`scripts/systemd-governance.py --host <h>` (same renderer as
systemd-governance.yml, which already expands `job_fleet: batch` into
every enabled `dispatch:systemd` job unit) and filters the plan by class
per mode — it never hand-picks unit names:

- `brake-batch` (default): batch class only — frees CPU/IO without
  touching services. Timer-driven units stay stopped only until the
  next timer fire (documented; brake does not mask/disable timers).
- `brake-inference`: batch + inference (ollama-class) — the
  2026-12-03/04 mddb-starvation profile.
- `brake-full`: all declared non-datastore classes — last resort before
  reboot. Datastore (mddb*/chaba-*/weaviate/litellm-db) is NEVER stopped
  unless `-e brake_include_datastore=true` is also passed.
- `cleanup`: non-destructive reclaim — `podman image prune -f`,
  `journalctl --user --vacuum-size=200M`, `uv cache clean` /
  `pip3 cache purge` when the tool exists, PPID=1 orphan listing
  (>1h, session-agent/systemd exclusions) with kill gated on BOTH
  `brake_apply=true` and `brake_kill_orphans=true`. No rm anywhere.

Every mode prints the exact class-derived unit list AND the
active-only subset that would actually be stopped BEFORE acting; every
run brackets actions with an uptime/loadavg/free -g/df -hT snapshot in
the recap. Mutation requires `-e brake_apply=true`; `--check --diff`
previews everything (systemd-module diffs for system-scope units).

## Verification (all dry-run — nothing stopped on any host)

Controller tony-dell, scratch copy at /tmp/emg-brake (real repo checkout
untouched):

- `ansible-lint playbooks/emergency-brake.yml`: 0 failures, 0 warnings,
  production profile (3 `command-instead-of-module` noqa'd — no
  user-scope systemd module exists).
- idc03 `--check --diff`:
  - brake-batch: 91 batch units derived (job fleet), 0 active — correct,
    fleet are timer-fired oneshots inactive between runs.
  - brake-inference: 94 units; ACTIVE stop list = ollama.service,
    embed-pool-shim.service, gemini-ollama-proxy.service.
  - brake-full: 108 units (all non-datastore), 17 active incl.
    litellm/caddy-edge/board-api/HA bridges; datastore absent.
  - brake-full + `brake_include_datastore=true`: datastore units
    correctly added to both lists.
  - `--tags brake-inference` alone resolves mode=brake-inference.
  - cleanup: empty class lists, cache probes ran, mutations skipped,
    orphan list printed (kill gated).
- tony-dell `--check --diff -e brake_apply=true`: system-scope
  `ollama.service` (fleet's only system unit) previews `changed`.

## Drift-validator note (card requirement)

systemd-governance validator/converge-check is NOT affected: it
validates drop-in FILES (99-cpu-*.conf), and stopping a unit never
removes drop-ins — brake-stopped units are runtime state, not config
drift. job-health-sweep checks `.timer` units, which the brake never
touches.

## How to verify / use

```
# on tony-dell, from ansible/:
ansible-playbook playbooks/emergency-brake.yml --limit idc03 \
  -e brake_mode=brake-batch                       # dry-run
ansible-playbook playbooks/emergency-brake.yml --limit idc03 \
  -e brake_mode=brake-inference -e brake_apply=true
```

Rollback: `systemctl --user start <unit>.service` (or let the timer
re-fire); governance drop-ins untouched; caches re-warm.

Commit: `6d1cecea0b7` on `dispatch/20261205-130856-build-ansible-playbooks-emerge`.
Not pushed (dispatch rules).

lessons:
- Jinja regex inside a YAML folded `>-` scalar: `\\.` reaches the template unprocessed and silently matches nothing — use a `[.]` character class instead. Cost one dry-run cycle of "0 active units" false negatives.
- set_fact cannot reference sibling keys in the same dict — each dependent derivation needs its own task (hit 3x while building the class->scope->active chain).
- ansible_run_tags is a plain list of the --tags values (['all'] when untagged) — a mode-tag override for -e vars works, but only if every task that must run carries the mode tag or `always`.
- ansible.cfg sets become=True globally — any playbook that must NOT escalate needs `become: false` at play level (and per-task `become: true` where needed, e.g. system-scope units).
- Scratch-copy testing on the controller needs inventory host_vars+group_vars too — missing vault become passwords/sudo-rs become_exe fail become tasks with misleading "interactive authentication required".
