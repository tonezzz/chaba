#!/usr/bin/env python3
"""NestCode corpus extractor (OPS-3547 / OPS-3522).

Pairs kanban card spec/brief with the net merged diff of its dispatch task.

Sources:
  - git: merge commits on origin/master first-parent chain. Two shapes:
      "Merge branch 'dispatch/<task_id>' into HEAD"  -> task_id = branch slug
      "Merge commit '<sha>' into HEAD"               -> inner commit subject
        "dispatch checkpoint: ... [<task_id>]" carries the task_id
  - cards: docs/ssot/kanban/cards/*.yml (+ archive/) action.task_id -> card

Per task_id we emit ONE record: diff from the first merge's first parent to
the last merge's second parent (net result of the whole dispatch), plus the
matched card's spec/brief/column as the conditioning text.

Output: evals/nestcode/corpus/pairs-<YYYYMMDD>.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "scripts"))

MERGE_BRANCH_RE = re.compile(r"Merge branch 'dispatch/(.+?)' into HEAD")
MERGE_SHA_RE = re.compile(r"Merge commit '([0-9a-f]{40})' into HEAD")
CHECKPOINT_RE = re.compile(r"\[([^\]]+)\]\s*$")

CARD_DIRS = [
    os.path.join(REPO, "docs/ssot/kanban/cards"),
    os.path.join(REPO, "docs/ssot/kanban/cards/archive"),
    os.path.join(REPO, "docs/ssot/kanban/card-archive"),
]


def git(*args: str, check: bool = True) -> str:
    p = subprocess.run(
        ["git", "-C", REPO, *args], capture_output=True, text=True, check=check
    )
    return p.stdout


def task_key_for_merge(merge_sha: str, subject: str) -> str | None:
    m = MERGE_BRANCH_RE.search(subject)
    if m:
        return m.group(1).rstrip("-") or m.group(1)
    m = MERGE_SHA_RE.search(subject)
    if m:
        inner = git("show", "-s", "--format=%s", m.group(1), check=False).strip()
        # checkpoint subjects end with [task_id]; also accept a bare dispatch/* ref
        cm = CHECKPOINT_RE.search(inner)
        if "dispatch" in inner.lower() and cm:
            return cm.group(1)
        bm = re.search(r"dispatch/([^\s'\"]+)", inner)
        if bm:
            return bm.group(1).rstrip("-")
    return None


def load_card_index() -> dict[str, dict]:
    """task_id -> {card_id, ref, title, column, spec, brief, action_result}."""
    try:
        from lib import card_json

        cards = []
        for d in CARD_DIRS:
            cards.extend(c for _, c in card_json.load_cards(d))
    except Exception:
        import glob

        import yaml

        cards = []
        for d in CARD_DIRS:
            for f in glob.glob(os.path.join(d, "*.yml")):
                try:
                    with open(f) as fh:
                        cards.append(yaml.safe_load(fh))
                except Exception:
                    pass
    index: dict[str, dict] = {}
    for c in cards:
        if not isinstance(c, dict):
            continue
        action = c.get("action") or {}
        tid = action.get("task_id") if isinstance(action, dict) else None
        if not tid:
            continue
        index[str(tid)] = {
            "card_id": c.get("id"),
            "ref": c.get("ref"),
            "title": c.get("title"),
            "column": c.get("column"),
            "spec": c.get("spec"),
            "brief": c.get("brief"),
            "action_result": action.get("result"),
        }
    return index


TASKS_DIR = os.path.expanduser("~/.local/share/devin-dispatch/tasks")
PROMPT_CAP = 12_000


def load_prompt_index() -> dict[str, str]:
    """task_key -> prompt.txt content (local dispatch task dirs, best-effort)."""
    index: dict[str, str] = {}
    if not os.path.isdir(TASKS_DIR):
        return index
    for name in os.listdir(TASKS_DIR):
        pf = os.path.join(TASKS_DIR, name, "prompt.txt")
        try:
            with open(pf, errors="replace") as fh:
                index[name] = fh.read(PROMPT_CAP)
        except OSError:
            pass
    return index


def match_prompt(task_key: str, prompts: dict[str, str]) -> str | None:
    if task_key in prompts:
        return prompts[task_key]
    for tid, text in prompts.items():
        if tid.startswith(task_key) or task_key.startswith(tid):
            return text
    return None


def match_card(task_key: str, index: dict[str, dict]) -> dict | None:
    if task_key in index:
        return index[task_key]
    # branch slugs are truncated (~50 chars); try prefix both ways
    for tid, card in index.items():
        if tid.startswith(task_key) or task_key.startswith(tid):
            return card
    return None


def collect_merges(ref: str) -> list[tuple[int, str, str, str]]:
    """[(pos, merge_sha, p1, p2)] on first-parent chain, chronological."""
    out = git("rev-list", "--first-parent", "--merges", ref).split()
    rows = []
    for pos, sha in enumerate(reversed(out)):
        meta = git("show", "-s", "--format=%s%x00%P", sha).strip().split("\x00")
        subject, parents = meta[0], meta[1].split()
        if len(parents) < 2:
            continue
        rows.append((pos, sha, parents[0], parents[1], subject))
    return rows


def diff_stat(base: str, head: str) -> tuple[list[str], int]:
    stat = git("diff", "--name-only", f"{base}..{head}", check=False)
    files = [l for l in stat.splitlines() if l.strip()]
    # byte size via numstat-free approach: use diff --shortstat for counts, and
    # measure actual diff bytes only for files we will emit
    return files, 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="origin/master")
    ap.add_argument("--max-diff-bytes", type=int, default=200_000)
    ap.add_argument("--out", default=None)
    ap.add_argument("--stats-only", action="store_true")
    args = ap.parse_args()

    t0 = time.time()
    print("[*] loading card index…", file=sys.stderr)
    index = load_card_index()
    print(f"    {len(index)} task_ids indexed", file=sys.stderr)
    prompts = load_prompt_index()
    print(f"    {len(prompts)} local task prompts", file=sys.stderr)

    merges = collect_merges(args.ref)
    print(f"[*] {len(merges)} merges on {args.ref}", file=sys.stderr)

    # group merge events by task key, keep chain order
    tasks: dict[str, list[tuple[int, str, str, str]]] = {}
    unmatched = 0
    for pos, sha, p1, p2, subject in merges:
        tk = task_key_for_merge(sha, subject)
        if not tk:
            continue
        tasks.setdefault(tk, []).append((pos, sha, p1, p2))

    stamp = time.strftime("%Y%m%d")
    out_path = args.out or os.path.join(
        REPO, "evals/nestcode/corpus", f"pairs-{stamp}.jsonl"
    )
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    n_pairs = n_cards = n_empty = n_trunc = n_prompt = 0
    with open(out_path, "w") as out:
        for tk, events in sorted(tasks.items()):
            events.sort()
            base = events[0][2]
            head = events[-1][3]
            files, _ = diff_stat(base, head)
            files = [f for f in files if not f.startswith("dispatch-outcome-")]
            if not files:
                n_empty += 1
                continue
            diff = git("diff", f"{base}..{head}", check=False)
            truncated = len(diff.encode()) > args.max_diff_bytes
            if truncated:
                diff = diff[: args.max_diff_bytes]
                n_trunc += 1
            card = match_card(tk, index)
            prompt = card["spec"] if card and card.get("spec") else match_prompt(tk, prompts)
            rec = {
                "task_key": tk,
                "prompt": prompt,
                "card_id": card["card_id"] if card else None,
                "ref": card["ref"] if card else None,
                "title": card["title"] if card else None,
                "column": card["column"] if card else None,
                "spec": card["spec"] if card else None,
                "brief": card["brief"] if card else None,
                "action_result": card["action_result"] if card else None,
                "base_sha": base,
                "head_sha": head,
                "merge_shas": [e[1] for e in events],
                "n_merges": len(events),
                "files": files,
                "n_files": len(files),
                "diff": diff,
                "diff_bytes": len(diff.encode()),
                "truncated": truncated,
            }
            if not args.stats_only:
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            n_pairs += 1
            if card:
                n_cards += 1
            else:
                unmatched += 1
            if prompt:
                n_prompt += 1

    size_mb = os.path.getsize(out_path) / 1e6 if not args.stats_only else 0
    print(
        f"[+] {n_pairs} pairs ({n_cards} card-matched, {unmatched} unmatched, "
        f"{n_prompt} with prompt/spec, {n_empty} empty-diff skipped, "
        f"{n_trunc} truncated) -> {out_path} "
        f"({size_mb:.1f} MB) in {time.time()-t0:.0f}s",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
