# Ansible (infra)

## Run playbooks (recommended)
From repo root (`/home/tony/tony-projects/infra`):

- Preferred wrapper:
  - `./ansible/run.sh ansible/playbooks/apply_desktop_idle_blank.yml`
  - Override target group: `./ansible/run.sh ansible/playbooks/apply_desktop_idle_blank.yml -e target_group=workstations`

- Or use repo-root `ansible.cfg` directly:
  - `ansible-playbook ansible/playbooks/apply_desktop_idle_blank.yml`

## Layout
- `roles/desktop_idle_blank/`: sets GNOME idle → blank policy (AC + battery) via `community.general.dconf`, with fail-fast checks.
- `inventory/hosts.ini`: host groups (e.g. `pc`).
- `group_vars/pc.yml`: policy values for PCs.
- `group_vars/server.yml`: policy disabled by default for servers/services.

## Notes
- Runs are intended for the logged-in desktop user session (needs user DBus session bus). The role fails fast if the session bus socket is missing.
- Repo root `ansible.cfg` is authoritative (absolute paths) so it works regardless of CWD.
