#!/usr/bin/env python3
"""secrets-vault-sync — push live rotating secret vars back into vault.yml.

Rotating credentials (OAuth refresh tokens etc.) change on the host when
consumed; secrets_vault only holds the provisioning seed. Slots declare
their rotating keys via `rotating_vars:` in
ansible/inventory/host_vars/<host>/vars.yml. This job reads each host's
live ~/.config/secrets/<slot> file and writes the current values back
into that host's vault.yml, so converge seeds and disaster recovery
stay fresh. secrets-converge.yml preserves live rotating vars on apply
(SEC-1801) — this script is the other half of the round-trip.

Runs on tony_dell (the always-on ansible controller; idc03 has no
ansible). Remote hosts are read over ssh using the inventory host_vars
dir name as the ssh alias; unreachable hosts are skipped with a warning
(their vault seed simply stays stale until the host is reachable again —
env files are also covered by secrets-collect.sh age backups).

Git coordination (card vault-yml-multi-writer-conflict-secrets-c36908):
vault.yml is ansible-vault whole-file ciphertext — any concurrent write
(re-encrypt) is a guaranteed merge conflict. This job is the ONLY
scheduled vault.yml writer fleet-wide; ad-hoc vault edits arrive via
dispatch->master merges. git-safe-pull/git-safe-push resolve vault.yml
conflicts upstream-wins (GENERATED_RE) with the local side preserved as
a .local-conflict-* sidecar — a lost local snapshot self-heals on the
next run since rotating vars are re-read from live env files.

Never prints secret values — output names hosts/slots/vars only.

Usage:
  secrets-vault-sync.py [--dry-run] [--host <inventory-host>] [--no-push]
"""
import argparse
import os
import re
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOST_VARS = REPO / "ansible" / "inventory" / "host_vars"
VAULT_PASSWORD_FILE = Path.home() / ".config" / "secrets" / "ansible-vault-password"
SECRETS_DIR = ".config/secrets"
SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=8"]

# Plain-scalar safety: rotating values land unquoted in vault.yml. Reject
# anything that could break YAML or inject structure — whitespace,
# leading indicator chars, ': ' or a trailing ':' (all absent from
# OAuth-token-shaped values, which may contain mid-string * and !).
_UNSAFE_VALUE = re.compile(r"\s|^[-?:,\[\]{}#&*!|>@`\"'%]|: |:$")


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def load_slots(host_dir: Path):
    """Return [(slot_name, [rotating vars])] for a host_vars dir."""
    vars_file = host_dir / "vars.yml"
    if not vars_file.exists():
        return []
    import yaml
    data = yaml.safe_load(vars_file.read_text()) or {}
    out = []
    for slot in data.get("secrets_slots") or []:
        rvars = slot.get("rotating_vars")
        if rvars:
            out.append((slot["name"], list(rvars)))
    return out


def fetch_live(host: str, slot: str) -> str | None:
    """Read the live env file. None = unreachable/missing."""
    if host == socket.gethostname().split(".")[0]:
        p = Path.home() / SECRETS_DIR / slot
        return p.read_text() if p.exists() else None
    r = sh(["ssh", *SSH_OPTS, host, "cat", f"~/{SECRETS_DIR}/{slot}"])
    return r.stdout if r.returncode == 0 and r.stdout else None


def parse_rotating(content: str, varnames):
    """{var: value} for declared vars present in an env file."""
    out = {}
    for line in content.splitlines():
        k, sep, v = line.partition("=")
        if sep and k.strip() in varnames:
            out[k.strip()] = v.strip()
    return out


def vault_edit(path: Path, updates: dict) -> bool:
    """Scoped text-edit secrets_vault[slot].vars in an encrypted vault.yml.

    updates: {slot: {var: new_value}}. Returns True if the file changed.
    Formatting outside the touched lines is preserved byte-for-byte.
    """
    with tempfile.NamedTemporaryFile("w", suffix=".yml", delete=False) as dec:
        dec_path = Path(dec.name)
    try:
        r = sh(["ansible-vault", "decrypt", str(path),
                "--vault-password-file", str(VAULT_PASSWORD_FILE),
                "--output", str(dec_path)])
        if r.returncode != 0:
            print(f"  ! ansible-vault decrypt failed for {path}: {r.stderr.strip()[:200]}", file=sys.stderr)
            return False
        text = dec_path.read_text()
        lines = text.splitlines(keepends=True)
        changed = False

        # locate 'secrets_vault:' top-level key
        sv_idx = next((i for i, l in enumerate(lines) if l.rstrip() == "secrets_vault:"), None)
        if sv_idx is None:
            print(f"  ! no secrets_vault: key in {path}", file=sys.stderr)
            return False

        for slot, varmap in updates.items():
            slot_re = re.compile(r"^  " + re.escape(slot) + r":\s*(#.*)?$")
            sidx = next((i for i in range(sv_idx + 1, len(lines))
                         if slot_re.match(lines[i])), None)
            if sidx is None:
                print(f"  ! slot {slot} not found in {path.name} — skipped", file=sys.stderr)
                continue
            # block ends at next 2-space key or dedent
            eidx = next((i for i in range(sidx + 1, len(lines))
                         if re.match(r"^(  \S|\S)", lines[i])), len(lines))
            # find 'vars:' inside the block
            vidx = next((i for i in range(sidx + 1, eidx)
                         if re.match(r"^    vars:\s*$", lines[i])), None)
            if vidx is None:
                print(f"  ! slot {slot} has no vars: block in {path.name} — skipped", file=sys.stderr)
                continue
            vars_indent = len(lines[vidx]) - len(lines[vidx].lstrip())
            for var, val in varmap.items():
                if _UNSAFE_VALUE.search(val):
                    print(f"  ! {path.parent.name}/{slot}.{var}: value rejected "
                          f"(unsafe chars) — skipped", file=sys.stderr)
                    continue
                var_re = re.compile(r"^(\s+" + re.escape(var) + r":)\s*.*$")
                vidx2 = next((i for i in range(vidx + 1, eidx)
                              if var_re.match(lines[i])
                              and len(lines[i]) - len(lines[i].lstrip()) > vars_indent), None)
                if vidx2 is None:
                    print(f"  ! {path.parent.name}/{slot}.{var}: not in vault — skipped", file=sys.stderr)
                    continue
                indent = lines[vidx2][:len(lines[vidx2]) - len(lines[vidx2].lstrip())]
                newline = f"{indent}{var}: {val}\n"
                if lines[vidx2] != newline:
                    lines[vidx2] = newline
                    changed = True

        if not changed:
            return False
        dec_path.write_text("".join(lines))
        out_tmp = path.with_suffix(path.suffix + ".new")
        r = sh(["ansible-vault", "encrypt", str(dec_path),
                "--vault-password-file", str(VAULT_PASSWORD_FILE),
                "--output", str(out_tmp)])
        if r.returncode != 0:
            print(f"  ! ansible-vault encrypt failed for {path}: {r.stderr.strip()[:200]}", file=sys.stderr)
            out_tmp.unlink(missing_ok=True)
            return False
        os.replace(out_tmp, path)
        return True
    finally:
        dec_path.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="report only, no writes")
    ap.add_argument("--host", help="limit to one inventory host dir")
    ap.add_argument("--no-push", action="store_true", help="commit locally, skip push")
    args = ap.parse_args()

    if not VAULT_PASSWORD_FILE.exists():
        sys.exit(f"vault password file missing: {VAULT_PASSWORD_FILE}")

    changed_files = []
    for host_dir in sorted(HOST_VARS.iterdir()):
        if not host_dir.is_dir():
            continue
        host = host_dir.name
        if args.host and host != args.host:
            continue
        slots = load_slots(host_dir)
        if not slots:
            continue
        updates = {}
        for slot, varnames in slots:
            content = fetch_live(host, slot)
            if content is None:
                print(f"{host}/{slot}: live file unreachable — skipped")
                continue
            live = parse_rotating(content, varnames)
            if not live:
                print(f"{host}/{slot}: no rotating vars in live file — skipped")
                continue
            updates[slot] = live
            print(f"{host}/{slot}: {sorted(live)} read from live file")
        if not updates:
            continue
        vault_path = host_dir / "vault.yml"
        if not vault_path.exists():
            print(f"{host}: no vault.yml — skipped")
            continue
        if args.dry_run:
            print(f"{host}: would update vault.yml for {sorted(updates)}")
            continue
        if vault_edit(vault_path, updates):
            changed_files.append(str(vault_path.relative_to(REPO)))
            print(f"{host}: vault.yml updated")
        else:
            print(f"{host}: vault.yml unchanged")

    if not changed_files:
        print("no vault changes")
        return 0
    if args.dry_run:
        return 0

    rel = [str(Path(f)) for f in changed_files]
    env = dict(os.environ, CHABA_ROLE_COMMIT_OK="1")
    msg = ("secrets: vault-sync rotating vars ("
           + ", ".join(Path(f).parent.name for f in changed_files) + ")")
    # pathspec commit: worktree state of these files only — never sweeps
    # unrelated staged changes on the exec checkout into this commit.
    c = sh(["git", "-C", str(REPO), "commit", "-m", msg, "--", *rel], env=env)
    if c.returncode != 0:
        print(f"git commit failed: {c.stderr.strip()[:300]}", file=sys.stderr)
        return 1
    print(f"committed: {msg}")
    if args.no_push:
        return 0
    p = sh([str(REPO / "scripts" / "git-safe-push.sh")], cwd=REPO)
    print(p.stdout.strip()[-500:] or p.stderr.strip()[-500:])
    return p.returncode


if __name__ == "__main__":
    sys.exit(main())
