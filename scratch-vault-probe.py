#!/usr/bin/env python3
"""Add/remove a probe var in vault secrets_vault['ada-ha/backend.env'].vars
via decrypt -> text edit -> encrypt. Prints nothing sensitive."""
import os
import re
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.abspath(__file__))
VAULT = os.path.join(REPO, "ansible/inventory/host_vars/idc03/vault.yml")
SLOT = "ada-ha/backend.env"
KEY = "ADA_CONVERGE_PROBE"
ENV = dict(os.environ, ANSIBLE_CONFIG=os.path.join(REPO, "ansible", "ansible.cfg"))


def main():
    action, value = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "")
    tmp = tempfile.mkdtemp(prefix="vault-probe-")
    os.chmod(tmp, 0o700)
    dec = os.path.join(tmp, "v.yml")
    try:
        subprocess.run(["ansible-vault", "decrypt", VAULT, "--output", dec],
                       check=True, env=ENV, capture_output=True)
        lines = open(dec).read().splitlines(keepends=True)

        # locate slot block
        s = next(i for i, l in enumerate(lines)
                 if re.match(rf"^  {re.escape(SLOT)}:\s*$", l))
        # find '    vars:' within block
        v = next(i for i in range(s + 1, len(lines))
                 if lines[i].startswith("    vars:"))
        # block end = next line at indent <= 2 that's a mapping key
        e = v + 1
        while e < len(lines):
            l = lines[e]
            if l.strip() and not l.startswith("      "):
                break
            e += 1

        if action == "add":
            lines.insert(v + 1, f"      {KEY}: {value}\n")
        elif action == "remove":
            lines = [l for l in lines
                     if not re.match(rf"^      {KEY}:", l)]
        else:
            raise SystemExit("action must be add|remove")

        open(dec, "w").writelines(lines)
        # sanity: probe present/absent as expected
        txt = open(dec).read()
        present = bool(re.search(rf"^      {KEY}:", txt, re.M))
        want = action == "add"
        if present != want:
            raise SystemExit("probe edit verification failed")
        subprocess.run(["ansible-vault", "encrypt", dec, "--output", VAULT],
                       check=True, env=ENV, capture_output=True)
        print(f"{action} ok")
    finally:
        for f in os.listdir(tmp):
            os.unlink(os.path.join(tmp, f))
        os.rmdir(tmp)


if __name__ == "__main__":
    main()
