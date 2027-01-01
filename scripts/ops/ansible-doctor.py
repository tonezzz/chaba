#!/usr/bin/env python3
"""ansible-doctor — controller preflight before running playbooks.

OPS-1650 (2026-12-02): a stale ansible checkout produced convincing-
looking become failures (OPS-1637) — vault files absent, become
passwords missing, and the errors looked like auth problems. Run this
first when ansible behave strangely:

    scripts/ops/ansible-doctor.py            # from repo root or ansible/
    scripts/ops/ansible-doctor.py --deep     # + become smoke on mn01

Checks (PASS/WARN/FAIL):
  1. ansible.cfg resolves (cwd, ./ansible/, ANSIBLE_CONFIG)
  2. vault_password_file exists and is non-empty
  3. a host_vars vault file actually decrypts with that key
  4. git checkout freshness vs origin/master + dirty ansible/ files
  5. ansible-playbook on PATH
  6. --deep: `ansible mn01 -b whoami` -> root (end-to-end become)

Exit 1 on any FAIL. WARNs are informational (dirty tree, behind
origin) — common during active work.
"""
import configparser
import os
import shutil
import subprocess
import sys
from pathlib import Path

RESULTS = []


def check(name: str, status: str, detail: str = "") -> None:
    RESULTS.append((status, name, detail))
    print(f"[{status:4}] {name}" + (f" — {detail}" if detail else ""))


def find_ansible_dir() -> Path | None:
    candidates = []
    env = os.environ.get("ANSIBLE_CONFIG")
    if env:
        candidates.append(Path(env).resolve().parent)
    candidates += [Path.cwd(), Path.cwd() / "ansible"]
    for c in candidates:
        if (c / "ansible.cfg").is_file():
            return c
    return None


def main() -> int:
    deep = "--deep" in sys.argv
    adir = find_ansible_dir()
    if adir is None:
        check("ansible.cfg", "FAIL",
              "not found in cwd, ./ansible/, or ANSIBLE_CONFIG — "
              "run from a chaba checkout's ansible/ dir")
        return 1
    check("ansible.cfg", "PASS", str(adir / "ansible.cfg"))

    cfg = configparser.ConfigParser()
    cfg.read(adir / "ansible.cfg")
    vpw = cfg.get("defaults", "vault_password_file",
                  fallback="~/.config/secrets/ansible-vault-password")
    vpw_path = Path(os.path.expanduser(vpw))
    if vpw_path.is_file() and vpw_path.stat().st_size > 0:
        check("vault_password_file", "PASS", str(vpw_path))
    else:
        check("vault_password_file", "FAIL",
              f"{vpw_path} missing/empty — vault files cannot decrypt; "
              "this is the OPS-1637 failure mode")

    # decrypt probe — pick any host_vars vault file, never print contents
    vault_files = sorted(adir.glob("inventory/host_vars/*/vault*.yml"))
    avault = shutil.which("ansible-vault") or str(
        Path.home() / ".local/bin/ansible-vault")
    if not vault_files:
        check("vault decrypt", "WARN", "no host_vars vault files found")
    else:
        probe = vault_files[0]
        # ansible-vault CLI does NOT read ansible.cfg's
        # vault_password_file — pass it explicitly.
        proc = subprocess.run(
            [avault, "view", "--vault-password-file", str(vpw_path),
             str(probe)],
            capture_output=True, text=True, timeout=30)
        if proc.returncode == 0 and proc.stdout.strip():
            check("vault decrypt", "PASS",
                  f"{probe.name} decrypts ({len(vault_files)} vault files)")
        else:
            check("vault decrypt", "FAIL",
                  f"{avault} view {probe.name} rc={proc.returncode} — "
                  "wrong/missing vault key")

    # git freshness — repo root is ansible/'s parent (or git's answer)
    try:
        top = subprocess.run(
            ["git", "-C", str(adir), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        top = ""
    if not top:
        check("git checkout", "WARN", "not a git repo?")
    else:
        def git(*a):
            return subprocess.run(["git", "-C", top, *a],
                                  capture_output=True, text=True,
                                  timeout=15).stdout.strip()
        branch = git("rev-parse", "--abbrev-ref", "HEAD")
        behind = git("rev-list", "--count", "HEAD..@{u}").strip() \
            if git("rev-parse", "--abbrev-ref", "@{u}") else "?"
        dirty = git("status", "--porcelain", "--", "ansible/").strip()
        ndirty = len([l for l in dirty.splitlines() if l.strip()])
        status = "PASS" if behind in ("0", "?") and ndirty == 0 else "WARN"
        check("git checkout", status,
              f"{Path(top).name} branch={branch} behind-origin={behind} "
              f"dirty-ansible-files={ndirty}"
              + (" (pull/commit before trusting results)" if status == "WARN"
                 else ""))

    apb = shutil.which("ansible-playbook")
    check("ansible-playbook", "PASS" if apb else "FAIL",
          apb or "not on PATH")

    if deep:
        # timeout -k wraps so expiry kills ansible's whole process group —
        # plain subprocess timeout only kills the direct child and forked
        # workers orphan into zombies.
        cmd = ["ansible", "mn01", "-i", "inventory/hosts.yml",
               "-m", "command", "-a", "whoami", "-b"]
        tbin = shutil.which("timeout")
        if tbin:
            cmd = [tbin, "-k", "30", "90", *cmd]
        proc = subprocess.run(
            cmd, cwd=str(adir), capture_output=True, text=True,
            timeout=180 if tbin else 90)
        out = proc.stdout + proc.stderr
        if "root" in out and proc.returncode == 0:
            check("become smoke (mn01)", "PASS", "ansible -b -> root")
        else:
            check("become smoke (mn01)", "FAIL",
                  (out.strip().splitlines() or ["no output"])[-1][:200])

    fails = [r for r in RESULTS if r[0] == "FAIL"]
    warns = [r for r in RESULTS if r[0] == "WARN"]
    print(f"\nansible-doctor: {len(RESULTS) - len(fails) - len(warns)} pass, "
          f"{len(warns)} warn, {len(fails)} fail")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
