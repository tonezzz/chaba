#!/usr/bin/env python3
"""Build the needs-graph silver corpus from workflow YAML.

Task: given two jobs' profiles from one workflow, decide whether A depends on B
(A's `needs` contains B). Positives are every real edge; negatives are sampled
from the non-edges of the same file (up to 3 per positive, deterministic rng
seeded by the file content hash). Files without any edge are skipped.
Provenance per row; derived examples only, raw YAML never written.
No secrets. No spend.
"""
import argparse
import base64
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from pipeline_corpus import (ALLOWED, block_of, family, gh_json,  # noqa: E402
                            fetch_repo, runner_class, search_files,
                            timeout_class)


def job_profile(jd: dict) -> str:
    steps = [block_of(s) for s in (jd.get("steps") or []) if isinstance(s, dict)]
    steps = [b for b in steps if b]
    fams = Counter(family(b) for b in steps)
    matrix = "yes" if isinstance(jd.get("strategy"), dict) and jd["strategy"].get("matrix") else "no"
    extra = "".join(f"; {k} {v}" for k, v in sorted(fams.items()) if k != "other")
    return (f"runner {runner_class(jd.get('runs-on'))}; timeout "
            f"{timeout_class(jd.get('timeout-minutes'))}; matrix {matrix}; "
            f"{len(steps)} steps{extra}")


def examples_from_file(text: str, repo: str, meta: dict):
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("jobs"), dict):
        return None
    jobs = {name: jd for name, jd in doc["jobs"].items() if isinstance(jd, dict)}
    if len(jobs) < 2:
        return None
    names = list(jobs)
    pos = []
    for a in names:
        needs = jobs[a].get("needs") or []
        needs = needs if isinstance(needs, list) else [needs]
        for b in needs:
            if b in jobs and b != a:
                pos.append((a, b))
    if not pos:
        return None
    pos_set = set(pos)
    neg = [(a, b) for a in names for b in names if a != b and (a, b) not in pos_set]
    rng = np.random.default_rng(int(meta["content_sha256"][:8], 16))
    keep_neg = min(len(neg), 3 * len(pos))
    neg = [neg[i] for i in rng.permutation(len(neg))[:keep_neg]] if keep_neg else []
    idx = {nm: i for i, nm in enumerate(names)}
    out = []
    for label, pairs in (("needs", pos), ("no-need", neg)):
        for a, b in pairs:
            task = (f"Job A: {job_profile(jobs[a])}. Job B: {job_profile(jobs[b])}. "
                    f"B listed before A: {'yes' if idx[b] < idx[a] else 'no'}. "
                    f"Does A depend on B (A needs B)? Answer needs or no-need.")
            out.append({
                "id": f"{repo}:{meta['file_path']}:{a}->{b}",
                "repo": repo, "license": meta["license"],
                "file_path": meta["file_path"], "blob_sha": meta["blob_sha"],
                "content_sha256": meta["content_sha256"],
                "ref": meta["ref"], "fetched_at": meta["fetched_at"],
                "task": task, "gold_block": label,
                "a": a, "b": b,
            })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-files", type=int, default=200)
    ap.add_argument("--max-per-repo", type=int, default=5)
    ap.add_argument("--out", default=str(ROOT / "needs-corpus.jsonl"))
    args = ap.parse_args()

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    records, stats = [], {"files_seen": 0, "files_used": 0, "repos": {},
                          "skipped_license": 0, "skipped_parse": 0,
                          "skipped_dupe": 0, "fetched_at": now, "_shas": set()}

    def add_text(text, repo, path, blob_sha, lic, ref):
        stats["files_seen"] += 1
        sha = hashlib.sha256(text.encode()).hexdigest()
        if sha in stats["_shas"]:
            stats["skipped_dupe"] += 1
            return
        stats["_shas"].add(sha)
        meta = {"file_path": path, "blob_sha": blob_sha, "license": lic,
                "content_sha256": sha, "ref": ref, "fetched_at": now}
        ex = examples_from_file(text, repo, meta)
        if ex is None:
            stats["skipped_parse"] += 1
            return
        records.extend(ex)
        stats["files_used"] += 1
        stats["repos"][repo] = stats["repos"].get(repo, 0) + 1

    for repo, base in (("local/tony-projects", Path("/home/tony/tony-projects/.github/workflows")),
                       ("local/chaba", Path("/home/tony/CascadeProjects/chaba/.github/workflows"))):
        if base.is_dir():
            for f in sorted(base.glob("*.y*ml")):
                add_text(f.read_text(encoding="utf-8", errors="replace"), repo,
                         str(f.name), "", "own", "working-tree")

    picks = search_files(["path:.github/workflows extension:yml",
                          "path:.github/workflows extension:yaml"],
                         args.max_files, args.max_per_repo)
    cache = {}
    for p in picks:
        info = fetch_repo(p["repo"], cache)
        if not info:
            stats["skipped_repo_info"] = stats.get("skipped_repo_info", 0) + 1
            continue
        if info["license"] not in ALLOWED:
            stats["skipped_license"] += 1
            continue
        try:
            d = gh_json(f"repos/{p['repo']}/contents/{p['path']}?ref={info['branch']}")
            text = base64.b64decode(d["content"]).decode("utf-8", errors="replace")
        except (RuntimeError, KeyError, ValueError):
            stats["skipped_parse"] += 1
            continue
        add_text(text, p["repo"], p["path"], p["blob_sha"], info["license"], info["branch"])

    stats.pop("_shas")
    Path(args.out).write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in records))
    (ROOT / "needs-corpus-stats.json").write_text(
        json.dumps(stats, indent=2, sort_keys=True) + "\n")
    gold = Counter(r["gold_block"] for r in records)
    print(json.dumps({"records": len(records), "files_used": stats["files_used"],
                      "repos": len(stats["repos"]), "gold": dict(gold),
                      "skipped": {k: stats[k] for k in
                                  ("skipped_license", "skipped_parse", "skipped_dupe")}},
                     indent=2))


if __name__ == "__main__":
    main()
