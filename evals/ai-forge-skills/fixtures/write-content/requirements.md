# Write-content task requirements

Write `outputs/playbook.yml` that:

- targets Debian-family hosts (`hosts: web` is fine for the fixture),
- installs `nginx` with `ansible.builtin.apt`,
- uses `state: present` (not `latest`),
- ensures the service is enabled and started with `ansible.builtin.service`,
- gives every task a name,
- uses `become: true` only on the package task,
- contains no secrets or hardcoded credentials.

Report the result of `ansible-lint --syntax-check` after writing the file.
