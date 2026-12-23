#!/usr/bin/env python3
"""merge-jobs-yaml — git merge driver for ssot.jobs.yml.

Registered as merge driver ``jobs-union`` for
``docs/ssot/infrastructure/ssot.jobs.yml`` via .gitattributes, armed
per checkout by git-safe-pull.sh / install-hooks.sh (same pattern as
merge-card-yaml.py / card-union). git calls:

    merge-jobs-yaml.py %O %A %B

%O = merge-base, %A = ours (written back), %B = theirs. Exit 0 = clean
merge; non-zero = leave the conflict for safe-pull's generated-path
resolver (local side preserved as .local-conflict-*, upstream-wins).

Why: docs/ssot/ is inside git-safe-pull's GENERATED_RE
(upstream-wins), so a hand-edited ssot.jobs.yml hunk that races
upstream appends was silently dropped — observed 2026-12-06 when the
first data-census entry vanished in a rebase race (OPS-1989). Job
entries are append-mostly ``- id:`` blocks keyed by (id, host); the
manifest is hand-edited source, not generated output, so union-merge
is the correct semantic — same precedent as card-union for kanban
cards (incident 2026-10-23).

Merge policy (text-level, formatting preserved):
  - jobs entries unioned by (id, host); ours order kept, theirs-only
    entries appended at the end of the jobs list.
  - same (id, host) with different content -> 3-way arbitrate against
    %O (merge-base): the side that differs from base wins; if BOTH
    sides changed the entry differently (or it was added on both
    sides differently) -> exit 1, real conflict left for the caller.
    (Flat "theirs wins" was a silent-revert hole: in a rebase %B is
    the replayed commit carrying stale content for entries it never
    touched, so upstream fixes were clobbered — observed 2026-12-19
    when ssot.jobs.yml litellm path fixes were reverted twice by
    dispatch merges, OPS-2706.)
  - entry in base, deleted on ours, unchanged on theirs -> deletion
    honored; deleted on ours but modified on theirs -> theirs kept
    (union-safe: a jobs manifest errs toward keeping entries).
  - any divergence OUTSIDE the jobs: list -> exit 1 (real conflict;
    config/conventions/related_files edits are not union-mergeable).
  - a block without ``  host:`` (e.g. a quoted note containing a
    literal col-0 ``- id:``) -> exit 1, never guess.

CLI: merge-jobs-yaml.py %O %A %B   (invoked by git, not by hand)
     merge-jobs-yaml.py --selftest
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

ID_RE = re.compile(r"^- id:\s*(\S+)", re.M)
HOST_RE = re.compile(r"^  host:\s*(\S+)", re.M)
JOBS_RE = re.compile(r"^jobs:\s*$", re.M)
TAIL_KEY_RE = re.compile(r"^related_files:", re.M)


def _split_jobs_region(text):
    """Return (head, prefix, blocks, tail) for the jobs: list region.

    head   — everything through the ``jobs:`` line
    prefix — lines between ``jobs:`` and the first ``- id:``
    blocks — list of line-lists, one per ``- id:`` entry
    tail   — from ``related_files:`` onward
    Returns None on any structural surprise (caller bails)."""
    mj = JOBS_RE.search(text)
    if not mj:
        return None
    mt = TAIL_KEY_RE.search(text, mj.end())
    end = mt.start() if mt else len(text)
    region = text[mj.end():end]
    head = text[:mj.end()]
    tail = text[end:]

    # split region on col-0 "- id:" lines
    marks = [m.start() for m in re.finditer(r"(?m)^- id:", region)]
    if not marks:
        return None
    prefix = region[:marks[0]]
    bounds = marks + [len(region)]
    blocks = []
    for i in range(len(marks)):
        blocks.append(region[bounds[i]:bounds[i + 1]])
    # every block must look like a job entry (has "  host:")
    for b in blocks:
        if not HOST_RE.search(b):
            return None
    return head, prefix, blocks, tail


def _key(block):
    mid = ID_RE.search(block)
    mhost = HOST_RE.search(block)
    ident = mid.group(1) if mid else "?"
    host = mhost.group(1) if mhost else "?"
    return (ident, host)


def _merge_jobs(ours_p: Path, theirs_p: Path,
                base_p: Path | None = None) -> int:
    ours = ours_p.read_text()
    theirs = theirs_p.read_text()
    base = base_p.read_text() if base_p else None

    o = _split_jobs_region(ours)
    t = _split_jobs_region(theirs)
    b = _split_jobs_region(base) if base else None
    if o is None or t is None or (base is not None and b is None):
        print("merge-jobs-yaml: cannot parse jobs: region — leaving "
              "conflict", file=sys.stderr)
        return 1
    o_head, o_prefix, o_blocks, o_tail = o
    t_head, t_prefix, t_blocks, t_tail = t

    # Non-jobs divergence -> real conflict, do not guess.
    if (o_head != t_head or o_prefix != t_prefix or o_tail != t_tail):
        print("merge-jobs-yaml: divergence outside jobs: entries — "
              "leaving conflict", file=sys.stderr)
        return 1

    base_map = {}
    if b is not None:
        for blk in b[2]:
            base_map[_key(blk)] = blk

    merged = {}
    order = []
    notes = []
    conflicts = []
    for blk in o_blocks:
        k = _key(blk)
        if k not in merged:
            order.append(k)
        merged[k] = blk
    ours_keys = {_key(blk) for blk in o_blocks}
    for blk in t_blocks:
        k = _key(blk)
        if k not in merged:
            # theirs-only — but honor an ours-side deletion of a
            # base entry when theirs kept it unchanged.
            if (b is not None and k in base_map
                    and k not in ours_keys and blk == base_map[k]):
                notes.append(f"deleted-on-ours {k[0]}@{k[1]}: deletion "
                             "honored")
                continue
            order.append(k)
            merged[k] = blk
            continue
        a_blk = merged[k]
        if a_blk == blk:
            continue
        # same (id, host), different content — arbitrate vs base.
        ob = base_map.get(k)
        if ob is None:
            # added independently on both sides, differently -> conflict
            conflicts.append(k)
            continue
        if blk == ob:
            continue  # theirs == base: ours changed, keep ours
        if a_blk == ob:
            merged[k] = blk  # ours == base: theirs changed, take theirs
            notes.append(f"same-key {k[0]}@{k[1]}: theirs changed vs "
                         "base, ours unchanged -> theirs")
            continue
        # both sides changed the same entry differently -> real conflict
        conflicts.append(k)

    if conflicts:
        print("merge-jobs-yaml: same-key divergent edits vs base: "
              + ", ".join(f"{i}@{h}" for i, h in conflicts[:6])
              + " — leaving conflict", file=sys.stderr)
        return 1

    out = (o_head + o_prefix
           + "".join(merged[k] for k in order) + o_tail)
    # atomic write — never shred %A mid-merge
    fd, tmp = tempfile.mkstemp(dir=str(ours_p.parent),
                               prefix=".jobs-merge-", suffix=".yml")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(out)
        os.replace(tmp, ours_p)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    if notes:
        print("merge-jobs-yaml: " + "; ".join(notes[:6]), file=sys.stderr)
    return 0


def _selftest() -> None:
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        ours_p = td / "ours.yml"
        theirs_p = td / "theirs.yml"
        base_p = td / "base.yml"

        head = "title: Jobs\njobs:\n"
        tail = "related_files: []\n"
        a = ("- id: alpha\n  name: A\n  host: h1\n  exec: one\n"
             "  note: 'line one\n    line two - id: not-a-block\n"
             "    cont'\n")
        b = "- id: beta\n  host: h1\n  exec: two\n"
        c = "- id: gamma\n  host: h2\n  exec: three\n"

        # disjoint appends both survive; ours order kept
        ours_p.write_text(head + a + b + tail)
        theirs_p.write_text(head + a + c + tail)
        assert _merge_jobs(ours_p, theirs_p) == 0
        out = ours_p.read_text()
        assert "alpha" in out and "beta" in out and "gamma" in out
        assert out.index("beta") < out.index("gamma")
        assert "not-a-block" in out  # col-0-ish note text preserved

        # same-key divergence, no base -> conflict (cannot arbitrate)
        ours_p.write_text(head + a.replace("one", "OURS") + tail)
        theirs_p.write_text(head + a.replace("one", "THEIRS") + tail)
        assert _merge_jobs(ours_p, theirs_p) == 1

        # 3-way: theirs == base (stale replay), ours changed -> ours wins
        # (the OPS-2706 silent-revert case: rebase replays a stale
        # branch version over an upstream fix)
        base_p.write_text(head + a + tail)
        ours_p.write_text(head + a.replace("one", "FIXED") + tail)
        theirs_p.write_text(head + a + tail)
        assert _merge_jobs(ours_p, theirs_p, base_p) == 0
        assert "FIXED" in ours_p.read_text()
        assert "exec: one\n" not in ours_p.read_text()

        # 3-way: ours == base, theirs changed -> theirs wins
        ours_p.write_text(head + a + tail)
        theirs_p.write_text(head + a.replace("one", "THEIRS") + tail)
        base_p.write_text(head + a + tail)
        assert _merge_jobs(ours_p, theirs_p, base_p) == 0
        assert "THEIRS" in ours_p.read_text()

        # 3-way: both changed same entry differently -> conflict
        ours_p.write_text(head + a.replace("one", "OURS") + tail)
        theirs_p.write_text(head + a.replace("one", "THEIRS") + tail)
        base_p.write_text(head + a + tail)
        assert _merge_jobs(ours_p, theirs_p, base_p) == 1

        # 3-way: entry deleted on ours, unchanged on theirs -> deletion
        ours_p.write_text(head + b + tail)
        theirs_p.write_text(head + a + b + tail)
        base_p.write_text(head + a + b + tail)
        assert _merge_jobs(ours_p, theirs_p, base_p) == 0
        out = ours_p.read_text()
        assert "alpha" not in out and "beta" in out

        # 3-way: entry deleted on ours but modified on theirs -> kept
        theirs_p.write_text(
            head + a.replace("one", "THEIRS-EDIT") + b + tail)
        assert _merge_jobs(ours_p, theirs_p, base_p) == 0
        assert "THEIRS-EDIT" in ours_p.read_text()

        # non-jobs divergence -> conflict preserved
        ours_p.write_text(head + a + tail + "note: ours\n")
        theirs_p.write_text(head + a + tail + "note: theirs\n")
        assert _merge_jobs(ours_p, theirs_p) == 1

        # block without host -> bail, not guess
        ours_p.write_text(head + a + "- id: orphan\n  exec: x\n" + tail)
        theirs_p.write_text(head + a + tail)
        assert _merge_jobs(ours_p, theirs_p) == 1

    print("merge-jobs-yaml: selftest OK")


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        _selftest()
        return 0
    if len(sys.argv) < 4:
        print(__doc__.strip().splitlines()[0], file=sys.stderr)
        print("usage: merge-jobs-yaml.py %O %A %B", file=sys.stderr)
        return 2
    return _merge_jobs(Path(sys.argv[2]), Path(sys.argv[3]),
                       Path(sys.argv[1]))


if __name__ == "__main__":
    sys.exit(main())
