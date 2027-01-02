# Dispatch Outcome: timer-alert-tony-dell-devin-desktop-triage

## Root Cause
`devin-desktop-triage.service` on `tony-dell` runs `scripts/ansible-run.sh playbooks/devin-desktop-triage.yml -e triage_apply=true` against `devin_desktop_hosts` (`tony-dell`, `tony-omen`, `tony-macbook`, `mn01`). When `tony-macbook` (a laptop) is asleep/offline, SSH times out and Ansible exits with `rc=4` (`unreachable=1`), causing `devin-desktop-triage.service` to fail with `result=exit-code` even though all reachable hosts (`tony-dell`, `tony-omen`, `mn01`) succeeded.

## Fix
Updated `ansible/playbooks/devin-desktop-triage.yml`:
- Added `ignore_unreachable: true` at the play level.
- Added `meta: end_host` (`when: triage_raw is unreachable`) right after `Run the triage classifier on the target host` so unreachable hosts exit the play cleanly before `Parse the verdict` (which expects `triage_raw.stdout_lines`).

## Verification
Ran `scripts/ansible-run.sh playbooks/devin-desktop-triage.yml` in this worktree with `tony-macbook` unreachable:
- `tony-dell`, `tony-omen`, `mn01` completed normally.
- `tony-macbook` was skipped cleanly via `meta: end_host`.
- `ansible-run.sh` exited with `code 0`.

```yaml
spec_coverage:
  - item: "Investigate devin-desktop-triage.service failure on tony-dell via journalctl"
    status: done
    note: "Checked journalctl --user -u devin-desktop-triage.service; found Ansible rc=4 due to tony-macbook unreachable."
  - item: "Fix playbook failure on unreachable hosts and verify"
    status: done
    note: "Added ignore_unreachable: true and meta: end_host in ansible/playbooks/devin-desktop-triage.yml; verified rc=0 with tony-macbook offline."

lessons:
  - "When adding ignore_unreachable: true to an Ansible play, pair it with meta: end_host (when: reg is unreachable) before any task that reads stdout_lines from the registered result."
```
