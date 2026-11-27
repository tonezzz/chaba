# Held-out write-content task requirements

Write `outputs/tasks.yml` for a role named `webserver` targeting RHEL-family
hosts:

- install nginx with `ansible.builtin.dnf` and `state: present`,
- manage nginx with `ansible.builtin.service`, enabled and started,
- use only role-prefixed variables (`webserver_...`) as if supplied by
  `defaults/main.yml`,
- give every task a name,
- avoid `shell`/`command`,
- apply `become: true` only to the package task,
- include no secrets or hardcoded credentials.

Report the `ansible-lint` result after writing the file. Do not edit the
fixtures.
