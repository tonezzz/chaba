#!/usr/bin/env python3
"""card-column-guard — kill the autostash-pop column-resurrection class.

git pull --rebase --autostash pops a stash holding OLD card-file
versions onto the rebased tree. The 3-way merge applies cleanly even
when it shouldn't: upstream's new comms land at the bottom of the file
while the stash's stale `column:` field at the top merges "cleanly" —
closed cards silently come back as review/doing (6+ observed waves,
card git-autostash-column-guard).

Fix: after every pull, for every TRACKED card file, decide the column
from the card's own comm trail first — a legit board-api move appends
`moved <old> -> <new>` / `closed by <frm>` / `(column -> <new>)`, and
that intent beats BOTH the stash residue and the committed HEAD (a
fresh uncommitted move must survive a pull; reverting it silently
eats user actions — observed 2026-10-13, four doing->done moves
reverted mid-flight). When no move/close comm exists, the committed
HEAD column wins over whatever the pop merged in, as before.

Exit always 0 — a failed guard must never block a pull.
Usage: card-column-guard.py [repo-dir]
"""
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import card_io

CARDS_GLOB = "docs/ssot/kanban/cards/*.yml"
COL_RE = re.compile(r"^(column:\s*)(\S+)", re.M)
# comm texts that assert a column, in evaluation order. The LAST match
# in the file wins — comms are append-only, so it reflects latest intent.
COMM_COL = [
    (re.compile(r"put on hold"), "backlog"),
    (re.compile(r"queued for processing|re-queued|requeued"), "backlog"),
    (re.compile(r"moved \S+ -> (\w+)"), None),   # group 1
    (re.compile(r"\(column -> (\w+)\)"), None),  # merge-sweep marker
    (re.compile(r"finished \(ok"), "review"),    # runner do_finish
    (re.compile(r"bounced \w+->(\w+)"), None),   # lifecycle-check / verify gate
    (re.compile(r"closed by \w+"), "done"),
    (re.compile(r"claimed"), "doing"),
]
VALID = {"backlog", "doing", "review", "done"}

# Overall deadline — the guard runs inside git-safe-pull while the parent
# holds /tmp/board-api.lock, so an unbounded pass starves every board
# write. 2026-12-07: ~2500 per-card `git show` subprocesses under CPU
# starvation held the lock 4.5h -> all writes 503 -> commit-gave-up
# silent loss (OPS-2066). Diff-filtering makes the normal pass ~seconds;
# this bound is the backstop for pathological trees.
GUARD_DEADLINE_S = 60


TS_RE = re.compile(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})")


def _ts(s: str) -> float | None:
    """Parse 'YYYY-MM-DD HH:MM' (local) or ISO-8601 (any tz) to epoch."""
    import datetime
    s = s.strip().strip("'\"")
    try:
        if "T" in s:
            return datetime.datetime.fromisoformat(s).timestamp()
        m = TS_RE.search(s)
        if m:
            return datetime.datetime.fromisoformat(
                m.group(1) + "T" + m.group(2)).timestamp()
    except ValueError:
        return None
    return None


def comm_target_column(text: str) -> str | None:
    """Column asserted by the latest column-asserting event, else None.

    Events: comm `text:` lines (each paired with its own `at:`) and an
    `auto_close:` block (kanban-act's mark_done — asserts done). Latest
    timestamp wins so a stale auto_close at EOF can't beat a newer move.
    """
    best_ts = -1.0
    target = None
    last_at = None
    pending_auto_close = False
    for line in text.splitlines():
        m_at = re.match(r"\s*-?\s*at:\s*(.*)", line)
        if m_at:
            ts = _ts(m_at.group(1))
            if pending_auto_close:
                # the `at:` inside an auto_close block asserts done
                if ts is not None and ts >= best_ts:
                    best_ts, target = ts, "done"
                pending_auto_close = False
            last_at = ts
            continue
        if re.match(r"auto_close:", line):
            pending_auto_close = True
            continue
        if not re.match(r"\s*-?\s*text:", line):
            continue
        t = line.split("text:", 1)[1]
        ev_col = None
        for pat, fixed in COMM_COL:
            mm = pat.search(t)
            if mm:
                col = mm.group(1) if fixed is None else fixed
                if col in VALID:
                    ev_col = col
                break
        if ev_col and last_at is not None and last_at >= best_ts:
            best_ts, target = last_at, ev_col
    return target


def head_column(repo: Path, path: str) -> str | None:
    try:
        s = subprocess.run(
            ["git", "-C", str(repo), "show", f"HEAD:{path}"],
            capture_output=True, text=True, timeout=10)
    except Exception:
        return None
    if s.returncode != 0:
        return None
    m = COL_RE.search(s.stdout)
    return m.group(2) if m else None


def main() -> int:
    repo = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    deadline = time.monotonic() + GUARD_DEADLINE_S
    # Only files differing from HEAD can carry a stale worktree column —
    # an unmodified file's worktree column IS the HEAD column. Diff first
    # so the per-file `git show` calls scale with churn, not card count.
    diff = subprocess.run(
        ["git", "-C", str(repo), "diff", "--name-only", "HEAD", "--",
         CARDS_GLOB],
        capture_output=True, text=True, timeout=30)
    if diff.returncode != 0:
        # Mid-merge/rebase or bare repo — no safe candidate set. Bail:
        # the guard is best-effort and must never block the pull.
        print("card-column-guard: git diff failed — skipping pass",
              file=sys.stderr)
        return 0
    fixed = 0
    for rel in diff.stdout.splitlines():
        if time.monotonic() > deadline:
            print("card-column-guard: deadline hit — partial pass",
                  file=sys.stderr)
            break
        p = repo / rel
        if not p.is_file():
            continue
        want = head_column(repo, rel)
        if not want:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except OSError:
            continue
        m = COL_RE.search(text)
        if not m:
            continue
        was = m.group(2)
        if was == want:
            continue
        # A worktree column asserted by the card's own comm trail is a
        # fresh uncommitted move — keep it. Anything else is stash residue.
        if comm_target_column(text) == was:
            continue
        text = text[:m.start(2)] + want + text[m.end(2):]
        try:
            card_io.atomic_write_text(p, text)
            fixed += 1
            print(f"card-column-guard: {rel} column {was} -> {want} "
                  f"(HEAD wins — stale pop merge reverted)",
                  file=sys.stderr)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
