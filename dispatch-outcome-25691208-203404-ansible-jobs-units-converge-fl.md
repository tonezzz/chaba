# dispatch outcome — jobs-units-converge-playbook (OPS-2079)

## What changed

Built `ansible/playbooks/jobs-units-converge.yml` — the fleet-wide install
half for rendered ssot.jobs.yml units, killing the per-host manual
scp/systemctl lane the card called out.

- **Playbook** (`ansible/playbooks/jobs-units-converge.yml`): consumes the
  committed `systemd/generated/<jobs_host>/` manifests (never a live
  render — manifest==render is already gated by jobs-render-drift +
  ci-standard). Copies units to `~/.config/systemd/user/`, daemon-reloads
  via the systemd module when bytes changed, enables+starts every rendered
  `.timer` (apply-gated on `jobs_units_apply=true`; `state: started` on a
  timer starts only the timer). Opt-in orphan prune
  (`jobs_units_prune=true`) removes installed units carrying the
  "rendered from ssot.jobs.yml" marker that are absent from the manifest.
  Ends with a read-only verify probe reporting rendered timers that are
  inactive or lack a next elapse (checks both Realtime and Monotonic
  elapse properties).
- **Inventory** (`ansible/inventory/hosts.yml`): new `jobs_units` group —
  tony-dell, tony-omen, idc02, idc03, con01, mn01, tony-macbook with
  `jobs_host` vars mapping to ssot.jobs.yml keys; retired idc01 excluded.
- **converge-check** (`scripts/ops/converge-check.py`): 7 CONVERGES entries.
  All changed modules are whitelist-safe (copy/file/systemd `state:
  started`), so detected drift auto-applies in the daily loop.
- **README** layout entry + trail doc
  `docs/ssot/jobs/ops/2026-12-08-jobs-units-converge.yml`.
- **Regenerated manifests**: first --check surfaced that committed
  `systemd/generated/` + `docs/ssot/generated/jobs.*.yml` were stale vs
  ssot.jobs.yml (missing RandomizedDelaySec jitter, ~24 unrendered job
  pairs, gold-thb-usd-lab ExecStart drift). Re-ran render-jobs.py +
  render-jobs-catalog.py; `jobs-render-drift.py --repo-only` now clean.

## Verification

- `ansible-playbook playbooks/jobs-units-converge.yml --check --diff
  --limit tony-dell -e jobs_units_apply=true` → rc=0; found real drift:
  ~150 units mode 0664→0644 normalization, missing
  `wp-cam-snapshot.{service,timer}` (new job never installed), stale
  gold-thb-usd-lab ExecStart. Verify: 107 rendered timers, 1 problem —
  exactly the class this playbook repairs.
- Same on `--limit idc03` → 151 timers, 0 problems, rc=0.
- `python3 scripts/ops/jobs-render-drift.py --repo-only` → 1 ok / 0 fail.

## Apply (post-merge, on tony-dell)

```
scripts/ansible-run.sh playbooks/jobs-units-converge.yml \
  -e jobs_units_apply=true                      # fleet
scripts/ansible-run.sh playbooks/jobs-units-converge.yml \
  --limit <host> -e jobs_units_apply=true       # one host
# add -e jobs_units_prune=true for orphan removal
```

Note: converge-check will auto-apply detected drift daily once merged —
that is the intended end-state (declared rendered units ARE the
converge), but the first post-merge sweep will normalize ~300 units'
file modes fleet-wide.

## Commits (dispatch branch, not pushed)

- `a173b736` chore(jobs): re-render ssot.jobs.yml manifests
- `99c48737` feat(ansible): jobs-units-converge — fleet rendered-unit install

lessons:
- lookup('fileglob') comma-joins matches into ONE string — copy loop
  iterated characters; use q('fileglob', ...) for a real list.
- systemd next-elapse probe must read BOTH NextElapseUSecRealtime and
  NextElapseUSecMonotonic — every:-cadence timers only populate the
  monotonic property.
- Committed systemd/generated/ manifests drift silently when
  ssot.jobs.yml or render-jobs.py changes without re-render+commit —
  first converge --check surfaced ~300 stale/missing units fleet-wide.
- Installed units are mode 0664 vs copy's 0644 — expect a one-time
  mode-only 'changed' on every unit at first converge.
