#!/usr/bin/env python3
"""wiki-ftp.py — FTP client for the ReadyIDC/Plesk MediaWiki webroot.

The wiki host (h3.gizmo-thailand.com -> origin 103.99.11.249) has no SSH ops
path; the Plesk FTP account lands directly in the MediaWiki docroot, which is
how LocalSettings.php and friends have been edited since 2026-11-06. The
*.surf-thailand.com names are Cloudflare-proxied and will NOT pass FTP —
always use the h3 name / origin IP stored in WIKI_FTP_HOST.

Credentials: WIKI_FTP_HOST / WIKI_FTP_USER / WIKI_FTP_PASSWORD from
~/.config/secrets/wiki-h3-gizmo.env (populated on tony-dell and idc02;
the ansible controllers). Override with --env-file. Secret values are
never printed.

TLS: explicit FTPS (AUTH TLS, port 21) is the default — the ProFTPD
server supports it (verified 2026-12-05) and plain FTP would send
credentials in cleartext. Implicit FTPS (990) is NOT supported by the
server. Use --no-tls only if AUTH TLS breaks.

Remote paths are relative to the FTP login dir (= the MediaWiki webroot).
A leading '/' is accepted and stripped. '..' components are rejected.

Usage:
  wiki-ftp.py list [remote_dir]                    # NLST (default: webroot)
  wiki-ftp.py fetch <remote> [-o local_path]       # download (default: ./basename)
  wiki-ftp.py push <local> <remote> [--no-backup]  # upload; backup ON by default:
                                                   # existing remote is downloaded
                                                   # to --backup-dir (default
                                                   # ~/.local/state/chaba/wiki-
                                                   # webroot/backups/) as
                                                   # <remote>.bak.YYYYMMDD-HHMMSS
                                                   # BEFORE STOR. Remote .bak
                                                   # siblings are NEVER created
                                                   # by default — the webroot is
                                                   # publicly served and
                                                   # extensionless .bak files
                                                   # leaked LocalSettings.php
                                                   # source (fixed 2026-12-05).
                                                   # --remote-backup opts back
                                                   # into the old on-host
                                                   # .bak rename for
                                                   # non-secret files only.
  wiki-ftp.py delete <remote> [--yes] [--dry-run]  # DELE; irreversible —
                                                   # requires --yes to execute
  wiki-ftp.py stat <remote>                        # SIZE + MDTM

Exit codes: 0 ok, 2 usage, 3 connection/auth, 4 remote file missing,
5 transfer/rename failure.
"""
from __future__ import annotations

import argparse
import ftplib
import os
import sys
import time

DEFAULT_ENV = os.path.expanduser("~/.config/secrets/wiki-h3-gizmo.env")
DEFAULT_BACKUP_DIR = os.path.expanduser(
    "~/.local/state/chaba/wiki-webroot/backups")
REQUIRED_VARS = ("WIKI_FTP_HOST", "WIKI_FTP_USER", "WIKI_FTP_PASSWORD")


def load_env(path: str) -> dict:
    env = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key = key.strip()
                if key.startswith("export "):
                    key = key[len("export "):].strip()
                val = val.strip().strip('"').strip("'")
                env[key] = val
    except OSError as exc:
        die(2, f"cannot read env file {path}: {exc}")
    missing = [k for k in REQUIRED_VARS if not env.get(k)]
    if missing:
        die(2, f"{path} lacks required vars: {', '.join(missing)}")
    return env


def die(code: int, msg: str) -> "None":
    print(f"wiki-ftp: {msg}", file=sys.stderr)
    sys.exit(code)


def norm_remote(path: str) -> str:
    """Normalize an FTP path relative to the login dir (webroot)."""
    p = path.strip()
    while p.startswith("/"):
        p = p[1:]
    parts = [seg for seg in p.split("/") if seg not in ("", ".")]
    if any(seg == ".." for seg in parts):
        die(2, f"remote path may not contain '..': {path}")
    return "/".join(parts)


def connect(env: dict, use_tls: bool = True) -> ftplib.FTP:
    host = env["WIKI_FTP_HOST"]
    port = int(env.get("WIKI_FTP_PORT") or 21)
    try:
        if use_tls:
            ftp = ftplib.FTP_TLS(timeout=30)
            ftp.connect(host, port)
            ftp.login(env["WIKI_FTP_USER"], env["WIKI_FTP_PASSWORD"])
            ftp.prot_p()  # encrypt the data channel too
        else:
            ftp = ftplib.FTP()
            ftp.connect(host, port, timeout=30)
            ftp.login(env["WIKI_FTP_USER"], env["WIKI_FTP_PASSWORD"])
    except ftplib.error_temp as exc:
        die(3, f"FTP login failed on {host}:{port}: {exc}")
    except OSError as exc:
        die(3, f"cannot reach {host}:{port}: {exc}")
    return ftp


def remote_exists(ftp: ftplib.FTP, remote: str) -> bool:
    try:
        ftp.size(remote)
        return True
    except ftplib.error_perm:
        return False
    except ftplib.error_temp as exc:
        die(5, f"SIZE {remote}: {exc}")


def cmd_list(ftp: ftplib.FTP, args) -> int:
    path = norm_remote(args.path) if args.path else ""
    try:
        names = ftp.nlst(path) if path else ftp.nlst()
    except ftplib.error_perm as exc:
        die(4, f"NLST {path or '/'}: {exc}")
    for n in sorted(names):
        print(n)
    return 0


def cmd_fetch(ftp: ftplib.FTP, args) -> int:
    remote = norm_remote(args.remote)
    local = args.out or os.path.basename(remote) or "index.php"
    try:
        with open(local, "wb") as fh:
            ftp.retrbinary(f"RETR {remote}", fh.write, blocksize=65536)
    except ftplib.error_perm as exc:
        die(4, f"RETR {remote}: {exc}")
    except OSError as exc:
        die(2, f"cannot write {local}: {exc}")
    print(f"OK fetch {remote} -> {local} ({os.path.getsize(local)} bytes)")
    return 0


def cmd_push(ftp: ftplib.FTP, args) -> int:
    remote = norm_remote(args.remote)
    if not os.path.isfile(args.local):
        die(2, f"local file not found: {args.local}")
    if args.dry_run:
        print(f"DRY-RUN push {args.local} -> {remote} (backup={'on' if not args.no_backup else 'off'})")
        return 0

    if not args.no_backup and remote_exists(ftp, remote):
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = f"{remote}.bak.{stamp}"
        if args.remote_backup:
            # legacy on-host backup — web-accessible; non-secret files only
            try:
                ftp.rename(remote, backup)
            except ftplib.error_perm as exc:
                die(5, f"backup rename {remote} -> {backup}: {exc}")
            print(f"backup {remote} -> {backup} (REMOTE — web-visible)")
        else:
            bdir = args.backup_dir or DEFAULT_BACKUP_DIR
            os.makedirs(bdir, exist_ok=True)
            local_bak = os.path.join(bdir, os.path.basename(backup))
            try:
                with open(local_bak, "wb") as fh:
                    ftp.retrbinary(f"RETR {remote}", fh.write, blocksize=65536)
            except (ftplib.error_perm, OSError) as exc:
                die(5, f"local backup of {remote}: {exc}")
            os.chmod(local_bak, 0o600)
            print(f"backup {remote} -> {local_bak} ({os.path.getsize(local_bak)} bytes)")

    parent = os.path.dirname(remote)
    if parent:
        # best-effort mkd -p for subdirs; webroot files need none of this
        cur = ""
        for seg in parent.split("/"):
            cur = f"{cur}/{seg}" if cur else seg
            try:
                ftp.mkd(cur)
            except ftplib.error_perm:
                pass  # exists

    try:
        with open(args.local, "rb") as fh:
            ftp.storbinary(f"STOR {remote}", fh, blocksize=65536)
    except ftplib.error_perm as exc:
        die(5, f"STOR {remote}: {exc}")
    except OSError as exc:
        die(2, f"cannot read {args.local}: {exc}")
    size = ftp.size(remote)
    print(f"OK push {args.local} -> {remote} ({size} bytes)")
    return 0


def cmd_stat(ftp: ftplib.FTP, args) -> int:
    remote = norm_remote(args.remote)
    try:
        size = ftp.size(remote)
        mdtm = ftp.sendcmd(f"MDTM {remote}")
    except ftplib.error_perm as exc:
        die(4, f"STAT {remote}: {exc}")
    print(f"{remote} size={size} mdtm={mdtm}")
    return 0


def cmd_delete(ftp: ftplib.FTP, args) -> int:
    remote = norm_remote(args.remote)
    if args.dry_run:
        print(f"DRY-RUN delete {remote}")
        return 0
    if not args.yes:
        die(2, f"delete is irreversible — re-run with --yes: {remote}")
    if not remote_exists(ftp, remote):
        die(4, f"remote file not found: {remote}")
    try:
        ftp.delete(remote)
    except ftplib.error_perm as exc:
        die(5, f"DELE {remote}: {exc}")
    print(f"OK delete {remote}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file", default=DEFAULT_ENV,
                    help=f"env file with WIKI_FTP_* (default {DEFAULT_ENV})")
    ap.add_argument("--tls", action=argparse.BooleanOptionalAction, default=True,
                    help="explicit FTPS via AUTH TLS (default; server supports it). "
                         "Use --no-tls only if AUTH TLS breaks")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("list", help="NLST a remote dir (default webroot)")
    p.add_argument("path", nargs="?", default="")
    p.set_defaults(fn=cmd_list)

    p = sub.add_parser("fetch", help="download a remote file")
    p.add_argument("remote")
    p.add_argument("-o", "--out", default=None, help="local path (default ./basename)")
    p.set_defaults(fn=cmd_fetch)

    p = sub.add_parser("push", help="upload a local file (local backup first)")
    p.add_argument("local")
    p.add_argument("remote")
    p.add_argument("--no-backup", action="store_true",
                   help="skip the pre-upload backup (NOT recommended)")
    p.add_argument("--remote-backup", action="store_true",
                   help="legacy: rename remote to <remote>.bak.<ts> on-host "
                        "(web-visible — non-secret files ONLY)")
    p.add_argument("--backup-dir", default=None,
                   help=f"local backup dir (default {DEFAULT_BACKUP_DIR})")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_push)

    p = sub.add_parser("stat", help="SIZE + MDTM of a remote file")
    p.add_argument("remote")
    p.set_defaults(fn=cmd_stat)

    p = sub.add_parser("delete", help="DELE a remote file (irreversible)")
    p.add_argument("remote")
    p.add_argument("--yes", action="store_true",
                   help="required to actually delete (irreversible)")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_delete)

    args = ap.parse_args()
    env = load_env(args.env_file)
    ftp = connect(env, use_tls=args.tls)
    try:
        return args.fn(ftp, args)
    finally:
        try:
            ftp.quit()
        except Exception:
            ftp.close()


if __name__ == "__main__":
    sys.exit(main())
