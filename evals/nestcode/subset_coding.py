#!/usr/bin/env python3
"""NestCode coding-shaped subset extractor (BEN-3570, feeds OPS-3522).

The v1 corpus pairs are ops-task-heavy: dispatch diffs touch the whole
repo and prompts carry a fixed devin-dispatch preamble. This script
carves out records where ONE code file dominates the diff (>=30 added
lines, not truncated) and emits a cleaned subset:

  prompt       = text after the 'Task:' marker (preamble stripped)
  target_file  = dominant code path (stage-2 hint / lang detection)
  reference    = that file's unified diff section only (not the whole
                 session diff — the eval conditions on the task, the
                 reference is for later similarity scoring)

Output: evals/nestcode/corpus/subset-coding-<YYYYMMDD>.jsonl (gitignored,
regenerable). Schema is run_eval-compatible plus target_file/added_lines.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CORPUS = os.path.join(REPO, "evals/nestcode/corpus")

CODE_EXT = (".py", ".sh", ".rs", ".js", ".ts", ".mjs", ".go")
MIN_ADDED = 30
TASK_RE = re.compile(r"^Task:\s*(.+)", re.S | re.M)


def file_sections(diff: str):
    """Yield (path, section_text, added, deleted, is_new) per file."""
    cur_path, cur, added, deleted, is_new = None, [], 0, 0, False

    def flush():
        nonlocal cur_path, cur, added, deleted, is_new
        if cur_path is not None:
            yield_path = cur_path
            yield (yield_path, "".join(cur), added, deleted, is_new)
        cur_path, cur, added, deleted, is_new = None, [], 0, 0, False

    for line in diff.splitlines(keepends=True):
        if line.startswith("diff --git"):
            yield from flush()
            m = re.match(r"diff --git a/\S+ b/(\S+)", line)
            cur_path = m.group(1) if m else None
            continue
        if cur_path is None:
            continue
        cur.append(line)
        if line.startswith("new file mode"):
            is_new = True
        elif line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            deleted += 1
    yield from flush()


def task_text(prompt: str) -> str:
    m = TASK_RE.search(prompt or "")
    if m:
        return m.group(1).strip()
    # non-dispatch prompts (prompt.txt from other producers) — strip a
    # generic 'You are running unattended' preamble if present
    p = (prompt or "").strip()
    idx = p.find("\n\n")
    return p if idx < 0 else p


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default=CORPUS)
    ap.add_argument("--min-added", type=int, default=MIN_ADDED)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    pairs = [
        os.path.join(args.corpus, f)
        for f in sorted(os.listdir(args.corpus))
        if f.startswith("pairs-") and f.endswith(".jsonl")
    ]
    out_path = args.out or os.path.join(
        args.corpus, f"subset-coding-{time.strftime('%Y%m%d')}.jsonl")

    n_in = n_out = 0
    with open(out_path, "w") as out:
        for pf in pairs:
            with open(pf) as fh:
                for line in fh:
                    n_in += 1
                    rec = json.loads(line)
                    if rec.get("truncated") or not rec.get("prompt"):
                        continue
                    best = None
                    for path, sect, added, deleted, is_new in \
                            file_sections(rec.get("diff") or ""):
                        if not path.endswith(CODE_EXT):
                            continue
                        if best is None or added > best[2]:
                            best = (path, sect, added, deleted, is_new)
                    if not best or best[2] < args.min_added:
                        continue
                    path, sect, added, deleted, is_new = best
                    tt = task_text(rec["prompt"])
                    if len(tt) < 40:
                        continue
                    sub = {
                        "task_key": rec["task_key"],
                        "card_id": rec.get("card_id"),
                        "ref": rec.get("ref"),
                        "title": rec.get("title"),
                        "column": rec.get("column"),
                        "prompt": tt[:8000],
                        "target_file": path,
                        "lang_hint": ".py" if path.endswith(".py") else (
                            ".sh" if path.endswith(".sh") else
                            ".rs" if path.endswith(".rs") else "other"),
                        "added_lines": added,
                        "deleted_lines": deleted,
                        "is_new_file": is_new,
                        "reference_diff": sect[:100_000],
                    }
                    out.write(json.dumps(sub, ensure_ascii=False) + "\n")
                    n_out += 1
    print(f"[+] {n_out}/{n_in} coding-shaped records -> {out_path}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
