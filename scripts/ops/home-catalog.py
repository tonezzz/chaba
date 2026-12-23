#!/usr/bin/env python3
"""home-catalog.py — read-only per-host catalog of ~ top-level entries.

Emits one JSON document on stdout:

  {host, home, generated_at, budget_s, entries_elapsed_s,
   entries: [{name, type, size_bytes, mtime, file_count,
              file_count_sampled, class_guess}],
   depth2: {".cache": [{name, type, size_bytes, mtime, class_guess}, ...],
            ...}}

Per top-level entry:
  name                basename under ~
  type                dir | file | link | other
  size_bytes          du -x -B1 -s (allocated bytes; null on timeout/error)
  mtime               ISO-8601 local time of the dirent itself
  file_count          regular-file count under the entry (0 for files,
                      null when the find pass exceeded the time budget)
  file_count_sampled  false when file_count is null
  class_guess         declared-data | tool-cache | vcs-checkout |
                      residue | unknown  (name heuristics — see
                      classify(); phase-2 tidy reviews these by hand)

depth2: for each name in --depth2-names (default .cache,.config,.local)
that exists as a directory, a children[] breakdown from one `du -d1` —
the per-subdir whale view phase-2 tidy needs (.cache 108G on tony-omen,
.config 88G on idc03).

Read-only: lstat/scandir + du/find subprocesses only; never writes.
stdlib only; designed to run under ansible and stay under ~60 s/host —
sizing runs in a worker pool, counting is deadline-bounded and largest
entries are counted first, so a blown budget degrades to
file_count=null rather than a late answer.

Usage:
  home-catalog.py [--home DIR] [--depth2-names .cache,.config,.local]
                  [--budget 50] [--workers 8]
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import socket
import subprocess
import sys
import time
from datetime import datetime

# --- classification heuristics (ordered; first match wins) -----------------

RESIDUE_RES = [
    re.compile(p, re.I) for p in (
        r"wt-salvage",                # dispatch worktree salvage dumps
        r"moved-\d{8}",               # dated host-migration moves
        r"\.disk\.tmp",               # npm crashed-mid-install residue
        r"\.tmp$", r"\.part$", r"\.partial$",
        r"\.bak$", r"\.old$", r"-old$",
        r"^\.Trash", r"(^|/)trash", r"\.crash",
        r"\.nfs\d",                   # stale NFS silly-rename files
    )
]

VCS_RES = [
    re.compile(p, re.I) for p in (
        r"cascadeprojects", r"checkouts?", r"worktrees?",
        r"(^|[-_.])repos?([-_.]|$)", r"(^|[-_.])projects?([-_.]|$)",
        r"^src$", r"^code$", r"^dev$",
    )
]

TOOL_CACHE_NAMES = {
    ".cache", ".npm", ".yarn", ".pnpm-store", ".bun", ".deno",
    ".cargo", ".rustup", ".gradle", ".m2", ".nuget", ".composer",
    ".nuget", ".vscode", ".cursor", ".windsurf", ".devin",
    ".venvs", ".virtualenvs", ".pyenv", ".nvm", ".local/share/Trash",
    ".antigravity", ".gemini", ".codeium",
}
TOOL_CACHE_RES = [
    re.compile(r"^\.cache", re.I),
    re.compile(r"(^|[-_.])(cache|caches)([-_.]|$)", re.I),
]

DECLARED_DATA_RES = [
    re.compile(p, re.I) for p in (
        r"mddb-backups?", r"(^|[-_.])backups?([-_.]|$)",
        r"media-corpus", r"(^|[-_.])models?([-_.]|$)", r"\.ollama",
        r"(^|[-_.])evals?([-_.]|$)", r"takeout",
        r"web-srv", r"^hub$", r"^var$", r"(^|[-_.])data([-_.]|$)",
        r"documents?", r"downloads?", r"pictures?", r"videos?",
        r"music?", r"desktop", r"(^|[-_.])archive([-_.]|$)",
    )
]


def classify(name: str, type_: str) -> str:
    """Best-effort class for a ~ entry. Unknown is honest — phase-2 review."""
    n = name.strip().lower()
    if type_ == "link":
        return "unknown"
    for rx in RESIDUE_RES:
        if rx.search(n):
            return "residue"
    for rx in VCS_RES:
        if rx.search(n):
            return "vcs-checkout"
    if n in TOOL_CACHE_NAMES or any(rx.search(n) for rx in TOOL_CACHE_RES):
        return "tool-cache"
    for rx in DECLARED_DATA_RES:
        if rx.search(n):
            return "declared-data"
    return "unknown"


def entry_type(path: str, st_mode: int) -> str:
    import stat as statmod
    if statmod.S_ISDIR(st_mode):
        return "dir"
    if statmod.S_ISREG(st_mode):
        return "file"
    if statmod.S_ISLNK(st_mode):
        return "link"
    return "other"


def iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def du_size(path: str, timeout: float) -> int | None:
    """Allocated bytes via du -x -B1 -s; None on timeout/error."""
    try:
        p = subprocess.run(
            ["du", "-x", "-B1", "-s", "--", path],
            capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return None
    # du exits 1 on permission-denied subdirs but still prints the total —
    # accept stdout whenever it parses (rc only flags partial reads).
    if not p.stdout.strip():
        return None
    try:
        return int(p.stdout.split()[0])
    except (ValueError, IndexError):
        return None


def du_children(path: str, timeout: float) -> list[dict] | None:
    """du -x -B1 -d1 children of a directory; None on timeout/error."""
    try:
        p = subprocess.run(
            ["du", "-x", "-B1", "-d1", "--", path],
            capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if not p.stdout.strip():
        return None
    out = []
    for line in p.stdout.splitlines():
        parts = line.split("\t", 1)
        if len(parts) != 2:
            continue
        try:
            size = int(parts[0])
        except ValueError:
            continue
        child = parts[1]
        if child == path or child.rstrip("/") == path.rstrip("/"):
            continue  # the dir's own total line
        name = os.path.basename(child.rstrip("/"))
        if not name:
            continue
        try:
            st = os.lstat(child)
            typ, mt = entry_type(child, st.st_mode), st.st_mtime
        except OSError:
            typ, mt = "other", None
        out.append({"name": name, "type": typ, "size_bytes": size,
                    "mtime": iso(mt), "class_guess": classify(name, typ)})
    out.sort(key=lambda e: -(e["size_bytes"] or 0))
    return out


def count_files(path: str, timeout: float) -> int | None:
    """Regular-file count via find -xdev -type f -print0 | tr -cd '\\0' |
    wc -c. -print0 keeps filenames with whitespace honest; -xdev matches
    du -x. Returns None on timeout/error."""
    try:
        p = subprocess.run(
            ["bash", "-c",
             'find -- "$1" -xdev -type f -print0 | tr -cd "\\0" | wc -c',
             "_", path],
            capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if p.returncode != 0:
        return None
    try:
        return int(p.stdout.strip())
    except ValueError:
        return None


def catalog(home: str, depth2_names: list[str], budget: float,
            workers: int) -> dict:
    t0 = time.monotonic()
    deadline = t0 + budget
    host = socket.gethostname().split(".")[0]

    # --- top-level entries -------------------------------------------------
    entries = []
    try:
        with os.scandir(home) as it:
            for d in it:
                try:
                    st = d.stat(follow_symlinks=False)
                except OSError:
                    continue
                typ = entry_type(d.path, st.st_mode)
                entries.append({
                    "name": d.name, "type": typ, "path": d.path,
                    "mtime": st.st_mtime,
                })
    except OSError as e:
        return {"host": host, "home": home, "error": f"scandir: {e}"}

    # --- phase A: sizes (parallel; each bounded) ---------------------------
    phase_a_deadline = t0 + budget * 0.55

    def size_one(e):
        remain = phase_a_deadline - time.monotonic()
        if remain <= 0.5:
            return None
        return du_size(e["path"], min(30.0, remain))

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        sizes = list(ex.map(size_one, entries))

    for e, size in zip(entries, sizes):
        e["size_bytes"] = size

    entries.sort(key=lambda e: -(e["size_bytes"] or -1))
    by_name = {e["name"]: e for e in entries}

    # --- phase B (shared deadline): depth-2 whale breakdown + file counts --
    # Both are full-tree traversals; run them in ONE pool so whichever
    # finishes inside the budget wins, and a blown budget degrades to
    # missing depth2 keys / file_count=null rather than a late answer.
    depth2_names_hit = [n for n in depth2_names
                        if (by_name.get(n) or {}).get("type") == "dir"]

    def count_one(e):
        remain = deadline - time.monotonic()
        if remain <= 0.5:
            return None
        if e["type"] == "file":
            return 1
        if e["type"] != "dir":
            return 0
        return count_files(e["path"], min(30.0, remain))

    counts = [None] * len(entries)
    depth2 = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {}
        for name in depth2_names_hit:
            futs[ex.submit(
                du_children, by_name[name]["path"],
                max(1.0, deadline - time.monotonic()))] = ("d2", name)
        for i, e in enumerate(entries):
            futs[ex.submit(count_one, e)] = ("cnt", i)
        for fut in concurrent.futures.as_completed(futs):
            kind, key = futs[fut]
            try:
                res = fut.result()
            except Exception:
                res = None
            if kind == "d2":
                if res is not None:
                    depth2[key] = res
            else:
                counts[key] = res

    out_entries = []
    for e, cnt in zip(entries, counts):
        out_entries.append({
            "name": e["name"],
            "type": e["type"],
            "size_bytes": e["size_bytes"],
            "mtime": iso(e["mtime"]),
            "file_count": cnt,
            "file_count_sampled": cnt is not None,
            "class_guess": classify(e["name"], e["type"]),
        })

    elapsed = round(time.monotonic() - t0, 1)
    return {
        "host": host,
        "home": home,
        "generated_at": iso(time.time()),
        "budget_s": budget,
        "elapsed_s": elapsed,
        "entries": out_entries,
        "depth2": depth2,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--home", default=os.path.expanduser("~"))
    ap.add_argument("--depth2-names", default=".cache,.config,.local")
    ap.add_argument("--budget", type=float, default=50.0,
                    help="total seconds before file_count sampling stops")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    depth2 = [n for n in args.depth2_names.split(",") if n]
    doc = catalog(args.home, depth2, args.budget, args.workers)
    json.dump(doc, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
