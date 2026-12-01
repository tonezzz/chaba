#!/usr/bin/env python3
"""Remote branch GC for chaba origin (card gc-decision-1239-remote-branches-on-chab-5b2ba8).

Classifies every remote head on origin as MERGED or UNMERGED relative to
origin/master, using `git cherry` (patch-id equivalence) so branches whose
commits landed via cherry-pick/rebase still count as merged.

Usage:
  remote-branch-gc.py                 # dry-run report to stdout
  remote-branch-gc.py --list-merged out.txt
  remote-branch-gc.py --apply         # git push origin --delete <merged...>
                                      # batches of 100; refuses if unmerged
                                      # count changed since classification

Requires: full fetch of remote heads first, e.g.
  git fetch origin '+refs/heads/*:refs/remotes/origin/*'
The default fetch refspec on job checkouts may only map master — this script
verifies ref count vs ls-remote and warns.
"""
import argparse
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

REPO = "."
DELETE_BATCH = 100
KEEP_PREFIXES = ("master",)


def sh(*args, check=True):
    return subprocess.run(args, cwd=REPO, capture_output=True, text=True, check=check)


def remote_heads():
    out = sh("git", "ls-remote", "--heads", "origin").stdout
    heads = {}
    for line in out.splitlines():
        sha, ref = line.split("\t")
        name = ref.removeprefix("refs/heads/")
        if name not in KEEP_PREFIXES:
            heads[name] = sha
    return heads


def local_tracking():
    out = sh("git", "for-each-ref", "refs/remotes/origin",
             "--format=%(refname:strip=3) %(objectname)").stdout
    return {n: s for n, s in (l.split() for l in out.splitlines()) if n != "HEAD"}


def cherry_plus(sha):
    out = sh("git", "cherry", "origin/master", sha).stdout
    return sum(1 for l in out.splitlines() if l.startswith("+"))


def classify(heads):
    """Return (merged, unmerged) name lists. git cherry is read-only and
    safe to run in parallel across branches."""
    def one(item):
        name, sha = item
        try:
            return name, cherry_plus(sha)
        except subprocess.CalledProcessError:
            return name, -1

    with ThreadPoolExecutor(max_workers=16) as ex:
        results = list(ex.map(one, sorted(heads.items())))
    merged = [n for n, plus in results if plus == 0]
    unmerged = [(n, "unfetchable" if plus < 0 else "unmerged-patches")
                for n, plus in results if plus != 0]
    return merged, unmerged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list-merged", metavar="FILE")
    ap.add_argument("--list-unmerged", metavar="FILE")
    ap.add_argument("--apply", action="store_true",
                    help="delete merged branches on origin (destructive)")
    args = ap.parse_args()

    heads = remote_heads()
    local = local_tracking()
    missing = [n for n in heads if n not in local]
    if missing:
        print(f"WARN: {len(missing)} remote heads lack local objects "
              f"(fetch refspec likely master-only). Run:\n"
              f"  git fetch origin '+refs/heads/*:refs/remotes/origin/*'",
              file=sys.stderr)
        sys.exit(2)

    merged, unmerged = classify(heads)
    print(f"remote heads (excl. master): {len(heads)}")
    print(f"merged (safe to delete):     {len(merged)}")
    print(f"unmerged (keep/escalate):     {len(unmerged)}")
    if unmerged:
        print("\nUNMERGED:")
        for n, _ in unmerged:
            print(f"  {n}")
    pref = Counter(n.split("/")[0] for n in merged)
    print("\nmerged by prefix:", dict(pref.most_common(10)))

    if args.list_merged:
        open(args.list_merged, "w").write("\n".join(merged) + "\n")
    if args.list_unmerged:
        open(args.list_unmerged, "w").write("\n".join(n for n, _ in unmerged) + "\n")

    if args.apply:
        if unmerged:
            print("\nRefusing --apply: unmerged branches present; "
                  "resolve/escalate them first.", file=sys.stderr)
            sys.exit(1)
        for i in range(0, len(merged), DELETE_BATCH):
            batch = merged[i:i + DELETE_BATCH]
            print(f"deleting batch {i // DELETE_BATCH + 1}: {len(batch)} branches")
            sh("git", "push", "origin", "--delete", *batch)
        print("done")


if __name__ == "__main__":
    main()
