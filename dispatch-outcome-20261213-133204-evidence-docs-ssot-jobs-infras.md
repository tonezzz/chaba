# Dispatch outcome — disk-remediate-sweep-var-tmp-podman-pull-be06c1

## What changed

`ansible/playbooks/disk-remediate.yml` T1 extended for the omen `/`
leak class documented in
`docs/ssot/jobs/infrastructure/2026-12-13-omen-root-fs-deleted-open-evidence.yml`:

- **(a) Podman pull-staging sweep** — new report probe counts/du's
  `/var/tmp/container_images_storage*` dirs older than
  `disk_podman_pulltmp_max_age_days` (7d); new T1 delete task removes
  them under the same `needs_fix + disk_remediate_apply + not
  check_mode` gate as every other fix task. Age-gate is safe: podman
  deletes staging dirs on success, tmpfiles `R!` cleans on boot, and a
  live pull's staging dir has a fresh mtime.
- **(b) Pytest basetemp retention** — new T1 task prunes
  `pytest-N` dirs inside each `/var/tmp/pytest-of-*`, keeping
  `pytest-current` (a symlink, never matched by `find -type d`) plus the
  newest `disk_pytest_keep_newest` (3) basetemps. Complements the
  existing whole-`pytest-of-*` 14-day age gate, which never reached
  inside still-fresh parent dirs.
- **(c) Disabled snap revisions** — report-only probe (become)
  counts revisions from `snap list --all` and sums
  `/var/lib/snapd/snaps/<name>_<rev>.snap` sizes; surfaced in the
  assessment debug line. Stays report-only per card spec (package-manager
  mutation, not cache cleanup). Podman volumes remain report-only too.

Header policy comment updated to name the new T1 class.

## Result / verification

- `scripts/ansible-run.sh playbooks/disk-remediate.yml --check --diff
  --limit tony-omen` → **ok=20 changed=0 failed=0 unreachable=0**.
  Probes returned live data: pull-staging 0 dirs ~0MiB (the ~27G was
  already manually cleaned — `/` now 44%, 54.7GiB avail), disabled snaps
  9 revs ~1476MiB.
- Fix tasks correctly skipped in check mode; pytest retention shell
  logic tested locally (keeps newest 3 + `pytest-current`, removes
  older `pytest-N`). `ansible-playbook --syntax-check` clean.
- No host mutations — check mode only; the apply path still requires
  `-e disk_remediate_apply=true`.

## Artifacts

- Commit `b13ae45a58c` on `dispatch/20261213-133204-evidence-docs-ssot-jobs-infras`
  (not pushed, per dispatch rules).
- Job trail: `docs/ssot/jobs/infrastructure/2026-12-13-disk-remediate-var-tmp-sweeps.yml`.

## Lessons

- check mode can't exercise the fix tasks (`not ansible_check_mode` in
  `when`) — test new shell bodies locally before relying on `--check`.
- `pytest-current` is a symlink: `find -type d` naturally excludes it;
  no special-case needed in retention scripts.
