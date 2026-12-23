#!/usr/bin/env python3
"""local-bin-census.py — read-only census of ~/.local/bin on one host.

Card local-bin-census-inventory-local-bin-fle-68ebd7 (OPS-1788 pattern
extension). Emits one JSON document on stdout:

  {host, at, bin_dir, entries_elapsed_s,
   entries: [{name, type, size, mtime, mode, sha256, link_target,
              shebang}],
   unit_refs: {name: [unit_path, ...]}}

Per entry:
  name         basename under the bin dir
  type         file | link | dir | other  (symlinks are NEVER followed
               for stat — link_target carries the raw readlink)
  size         st_size (link: length of target path)
  mtime        ISO-8601 local time
  mode         octal permission bits (e.g. "0755")
  sha256       hex digest of file CONTENTS for regular files up to
               --max-sha-mb (default 64); null for larger files, links,
               dirs and other non-regular types
  link_target  readlink result for symlinks, else null
  shebang      first line (<=300 chars) when it starts with #! — the
               report side uses it to spot tool-shim scripts installed
               under ~/.local/share (uv tool / pipx / devin cli shims)

unit_refs: single grep pass over systemd unit files
(~/.config/systemd/user + /etc/systemd/system, *.service/*.timer/*.path)
collecting which ~/.local/bin basenames each unit's ExecStart (or any
line) references. This is LIVE evidence — the report side intersects it
with the SSOT-declared unit set to decide 'referenced by a declared
unit'. Raw cmdlines are never collected; unit paths + script names only.

Read-only: scandir/lstat/readlink/sha256/grep subprocesses only; never
writes. stdlib only; designed to run under ansible and stay well under
~30 s/host.

Usage:
  local-bin-census.py [--bin-dir DIR] [--home DIR] [--max-sha-mb 64]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import stat as statmod
import subprocess
import sys
import time
from datetime import datetime

UNIT_DIRS = [
    "~/.config/systemd/user",
    "/etc/systemd/system",
]
UNIT_SUFFIXES = (".service", ".timer", ".path", ".socket")


def iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def entry_type(st_mode: int) -> str:
    if statmod.S_ISDIR(st_mode):
        return "dir"
    if statmod.S_ISREG(st_mode):
        return "file"
    if statmod.S_ISLNK(st_mode):
        return "link"
    return "other"


def sha256_file(path: str, max_bytes: int) -> str | None:
    try:
        if os.path.getsize(path) > max_bytes:
            return None
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def shebang_of(path: str) -> str | None:
    try:
        with open(path, "rb") as f:
            first = f.readline(400)
    except OSError:
        return None
    if first.startswith(b"#!"):
        return first.decode("utf-8", "replace").strip()[:300]
    return None


def unit_refs(bin_names: set[str], home: str) -> dict[str, list[str]]:
    """Map ~/.local/bin basenames -> unit files referencing them.

    One pass: list unit files, grep each for '/.local/bin/<name>' tokens.
    Only names present in bin_names are recorded. Missing dirs are fine.
    """
    refs: dict[str, list[str]] = {}
    if not bin_names:
        return refs
    dirs = []
    for d in UNIT_DIRS:
        p = os.path.expanduser(d) if d.startswith("~") else d
        if os.path.isdir(p):
            dirs.append(p)
    if not dirs:
        return refs
    # Build one alternation regex of the exact basenames we care about.
    import re
    names = sorted(bin_names, key=len, reverse=True)
    pat = re.compile(
        r"/\.local/bin/(" + "|".join(re.escape(n) for n in names) + r")"
        r"(?![\w.~+-])")
    for d in dirs:
        try:
            candidates = []
            for fn in os.listdir(d):
                if not fn.endswith(UNIT_SUFFIXES):
                    continue
                p = os.path.join(d, fn)
                if os.path.isfile(p) or os.path.islink(p):
                    candidates.append(p)
        except OSError:
            continue
        for p in candidates:
            try:
                with open(p, "r", errors="replace") as f:
                    text = f.read()
            except OSError:
                continue
            for m in pat.finditer(text):
                refs.setdefault(m.group(1), []).append(p)
    for v in refs.values():
        v.sort()
    return refs


def census(bin_dir: str, home: str, max_sha_bytes: int) -> dict:
    t0 = time.monotonic()
    host = socket.gethostname().split(".")[0]
    entries = []
    try:
        with os.scandir(bin_dir) as it:
            dirents = list(it)
    except OSError as e:
        return {"host": host, "bin_dir": bin_dir,
                "error": f"scandir: {e}"}

    for d in dirents:
        try:
            st = d.stat(follow_symlinks=False)
        except OSError:
            continue
        typ = entry_type(st.st_mode)
        e = {
            "name": d.name,
            "type": typ,
            "size": st.st_size,
            "mtime": iso(st.st_mtime),
            "mode": oct(statmod.S_IMODE(st.st_mode)),
            "sha256": None,
            "link_target": None,
            "shebang": None,
        }
        if typ == "link":
            try:
                e["link_target"] = os.readlink(d.path)
            except OSError:
                pass
        elif typ == "file":
            e["sha256"] = sha256_file(d.path, max_sha_bytes)
            e["shebang"] = shebang_of(d.path)
        entries.append(e)

    entries.sort(key=lambda e: e["name"])
    names = {e["name"] for e in entries if e["type"] in ("file", "link")}
    refs = unit_refs(names, home)

    return {
        "host": host,
        "at": iso(time.time()),
        "bin_dir": bin_dir,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "entries": entries,
        "unit_refs": refs,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bin-dir",
                    default=os.path.expanduser("~/.local/bin"))
    ap.add_argument("--home", default=os.path.expanduser("~"))
    ap.add_argument("--max-sha-mb", type=int, default=64)
    args = ap.parse_args()

    doc = census(args.bin_dir, args.home, args.max_sha_mb * (1 << 20))
    json.dump(doc, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
