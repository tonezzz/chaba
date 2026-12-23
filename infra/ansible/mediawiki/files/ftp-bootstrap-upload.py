#!/usr/bin/env python3
"""Draft FTP/FTPS bootstrap uploader for H3 MediaWiki hardening.

Safety: dry-run by default. No secrets hardcoded. Use env vars:
  WIKI_FTP_HOST, WIKI_FTP_USER, WIKI_FTP_PASSWORD, WIKI_FTP_PORT (optional, 21),
  WIKI_FTP_TLS=1 (default, use FTPS), WIKI_FTP_DOCROOT (remote wiki docroot).

Example:
  export WIKI_FTP_HOST=103.99.11.249
  export WIKI_FTP_USER=...
  export WIKI_FTP_PASSWORD=...
  export WIKI_FTP_DOCROOT=/httpdocs/wiki.h3.gizmo-thailand.com   # VERIFY
  python3 ftp-bootstrap-upload.py
  python3 ftp-bootstrap-upload.py --apply
"""
from __future__ import annotations
import argparse, io, os, posixpath, sys, ftplib
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
HARDENING_LOCAL = os.path.join(HERE, "LocalSettings.h3-hardening.php")
INCLUDE_BLOCK = """# BEGIN ANSIBLE H3 MEDIAWIKI HARDENING\nrequire_once __DIR__ . '/LocalSettings.h3-hardening.php';\n# END ANSIBLE H3 MEDIAWIKI HARDENING\n"""


def env(*names, default=None, required=False):
    for name in names:
        v = os.environ.get(name)
        if v:
            return v
    if required:
        print(f"missing env: {' or '.join(names)}", file=sys.stderr)
        sys.exit(2)
    return default


def connect():
    host = env("WIKI_FTP_HOST", "MW_FTP_HOST", required=True)
    user = env("WIKI_FTP_USER", "MW_FTP_USER", required=True)
    pw = env("WIKI_FTP_PASSWORD", "WIKI_FTP_PASS", "MW_FTP_PASS", required=True)
    port = int(env("WIKI_FTP_PORT", "MW_FTP_PORT", default="21"))
    tls = env("WIKI_FTP_TLS", "MW_FTP_TLS", default="1") != "0"
    ftp = ftplib.FTP_TLS() if tls else ftplib.FTP()
    ftp.connect(host, port, timeout=30)
    ftp.login(user, pw)
    if tls:
        ftp.prot_p()
    return ftp


def fetch(ftp, path):
    buf = io.BytesIO()
    ftp.retrbinary(f"RETR {path}", buf.write)
    return buf.getvalue()


def upload(ftp, path, data: bytes):
    ftp.storbinary(f"STOR {path}", io.BytesIO(data))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="perform changes (default dry-run)")
    ap.add_argument("--docroot", default=os.environ.get("WIKI_FTP_DOCROOT") or os.environ.get("MW_FTP_DOCROOT", ""))
    args = ap.parse_args()
    if not args.docroot:
        print("set --docroot or WIKI_FTP_DOCROOT", file=sys.stderr)
        sys.exit(2)

    hardening = open(HARDENING_LOCAL, "rb").read()
    remote_ls = posixpath.join(args.docroot, "LocalSettings.php")
    remote_h = posixpath.join(args.docroot, "LocalSettings.h3-hardening.php")
    backup = remote_ls + ".bak." + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "-spam-hardening"

    ftp = connect()
    try:
        ls = fetch(ftp, remote_ls).decode("utf-8", "replace")
        has_include = "LocalSettings.h3-hardening.php" in ls
        print(f"FOUND {remote_ls} ({len(ls)} bytes)")
        print(f"FOUND hardening local {HARDENING_LOCAL} ({len(hardening)} bytes)")
        print(f"INCLUDE_PRESENT={has_include}")
        print(f"REMOTE_HARDENING={remote_h}")
        print(f"BACKUP={backup}")
        if not args.apply:
            print("DRY_RUN: no changes made. Re-run with --apply.")
            return
        upload(ftp, backup, ls.encode("utf-8"))
        print(f"UPLOADED_BACKUP {backup}")
        upload(ftp, remote_h, hardening)
        print(f"UPLOADED {remote_h}")
        if not has_include:
            new_ls = ls.rstrip() + "\n\n" + INCLUDE_BLOCK
            upload(ftp, remote_ls, new_ls.encode("utf-8"))
            print(f"UPDATED {remote_ls} (include appended)")
        else:
            print(f"UNCHANGED {remote_ls} (include already present)")
        print("DONE. Verify with php -l on host/Plesk terminal and load Special:Version.")
    finally:
        try: ftp.quit()
        except Exception: pass

if __name__ == "__main__":
    main()
