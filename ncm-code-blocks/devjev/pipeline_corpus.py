#!/usr/bin/env python3
"""Build the pipeline-next-step silver corpus from workflow YAML.

Spec: pipeline-task-spec.md. Stores DERIVED examples + provenance only --
raw third-party YAML is fetched in memory and never written.

Usage:
  python3 pipeline_corpus.py --max-files 240 --max-per-repo 6
  python3 pipeline_corpus.py --local-only      # own corpus (clean license)
No secrets. No spend.
"""
import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
ALLOWED = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC"}

RUN_RULES = [
    ("test", r"\b(pytest|unittest|npm (run )?test|yarn test|go test|cargo test|jest|mocha|tox)\b"),
    ("lint", r"\b(lint|flake8|ruff|eslint|prettier|shellcheck|ansible-lint|clippy|mypy|black --check)\b"),
    ("install-deps", r"\b(pip3? install|npm (install|ci)|yarn install|apt-get install|apt install|"
                     r"go mod download|poetry install|uv pip|composer install)\b"),
    ("build", r"\b(npm run build|yarn build|make\b|go build|cargo build|docker build|mvn |gradle )\b"),
    ("deploy", r"\b(deploy|kubectl|terraform apply|ansible-playbook|helm upgrade|gh release|docker push)\b"),
    ("other-run", r"."),
]


def block_of(step: dict) -> str | None:
    uses = step.get("uses")
    if isinstance(uses, str) and uses.strip():
        parts = uses.strip().lower().split("@")[0].split("/")
        return "/".join(parts[:2]) if len(parts) >= 2 else parts[0]
    run = step.get("run")
    if isinstance(run, str) and run.strip():
        low = run.lower()
        for name, pat in RUN_RULES:
            if re.search(pat, low):
                return f"run-{name}"
    return None


def family(block: str) -> str:
    if block == "actions/checkout":
        return "checkout"
    if block.startswith("actions/setup-"):
        return "setup"
    if block.endswith("upload-artifact") or block.endswith("download-artifact"):
        return "artifact"
    if block.startswith("actions/cache"):
        return "cache"
    if block.startswith("run-"):
        return "run"
    return "other"


FAMILIES = ("checkout", "setup", "install", "test", "build", "artifact", "other")


def fam_counts(prefix):
    from collections import Counter
    c = Counter(family(b) for b in prefix)
    # fold run-* into declared families for readability
    c["other"] += c.pop("run", 0)
    c["install"] = sum(1 for b in prefix if b == "run-install-deps")
    c["test"] = sum(1 for b in prefix if b == "run-test")
    c["build"] = sum(1 for b in prefix if b == "run-build")
    return {f: c.get(f, 0) for f in FAMILIES}


def runner_class(runs_on) -> str:
    v = runs_on if isinstance(runs_on, str) else " ".join(map(str, runs_on or []))
    v = v.lower()
    for k in ("ubuntu", "windows", "macos"):
        if k in v:
            return k
    return "self-hosted" if "self-hosted" in v else "other"


def timeout_class(t) -> str:
    if not isinstance(t, int):
        return "default"
    return "short" if t < 15 else ("medium" if t < 60 else "long")


def examples_from_file(text: str, repo: str, meta: dict):
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    if not isinstance(doc, dict):
        return None
    jobs = doc.get("jobs")
    if not isinstance(jobs, dict):
        return None
    out = []
    for job_name, jd in jobs.items():
        if not isinstance(jd, dict):
            continue
        steps = jd.get("steps")
        if not isinstance(steps, list):
            continue
        blocks = [block_of(s) for s in steps if isinstance(s, dict)]
        blocks = [b for b in blocks if b]
        if len(blocks) < 2:
            continue
        needs = jd.get("needs") or []
        needs_n = len(needs) if isinstance(needs, list) else 1
        matrix = "yes" if isinstance(jd.get("strategy"), dict) and jd["strategy"].get("matrix") else "no"
        facts = (f"Job requirement: runner {runner_class(jd.get('runs-on'))}; needs {needs_n}; "
                 f"timeout {timeout_class(jd.get('timeout-minutes'))}; matrix {matrix}; "
                 f"steps {len(blocks)}; "
                 f"artifacts {sum(1 for b in blocks if b.endswith('upload-artifact'))}; "
                 f"fetches {sum(1 for b in blocks if b == 'actions/checkout' or b.endswith('download-artifact'))}")
        for k in range(1, len(blocks)):
            prefix = blocks[:k]
            fc = fam_counts(prefix)
            task = (f"{facts}. So far: " +
                    ", ".join(f"{f} {fc[f]}" for f in FAMILIES) +
                    f". Assembled before: {' > '.join(prefix)}. "
                    f"Remaining steps: {len(blocks) - k}. Choose the next step block.")
            out.append({
                "id": f"{repo}:{meta['file_path']}:{job_name}:{k}",
                "repo": repo, "license": meta["license"],
                "file_path": meta["file_path"], "blob_sha": meta["blob_sha"],
                "content_sha256": meta["content_sha256"],
                "ref": meta["ref"], "fetched_at": meta["fetched_at"],
                "task": task, "gold_block": blocks[k],
                "prefix": prefix, "remaining": len(blocks) - k,
            })
    return out


def gh_json(*args):
    r = subprocess.run(["gh", "api", *args], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[:200])
    return json.loads(r.stdout)


def fetch_repo(owner_name: str, cache: dict) -> dict | None:
    if owner_name in cache:
        return cache[owner_name]
    try:
        d = gh_json(f"repos/{owner_name}")
    except RuntimeError:
        cache[owner_name] = None
        return None
    lic = ((d.get("license") or {}).get("spdx_id") or "").strip()
    cache[owner_name] = {"license": lic, "branch": d.get("default_branch") or "main"}
    return cache[owner_name]


def search_files(queries, max_files, max_per_repo):
    seen, picks = set(), []
    from collections import Counter
    per_repo = Counter()
    for q in queries:
        try:
            d = gh_json("-X", "GET", "search/code", "-f", f"q={q}", "-f", "per_page=100")
        except RuntimeError as e:
            print(f"search failed for {q!r}: {e}", file=sys.stderr)
            continue
        for item in d.get("items", []):
            repo = item["repository"]["full_name"]
            key = (repo, item["path"])
            if key in seen:
                continue
            seen.add(key)
            if per_repo[repo] >= max_per_repo:
                continue
            per_repo[repo] += 1
            picks.append({"repo": repo, "path": item["path"], "blob_sha": item["sha"]})
            if len(picks) >= max_files:
                return picks
    return picks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-files", type=int, default=240)
    ap.add_argument("--max-per-repo", type=int, default=6)
    ap.add_argument("--local-only", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "pipeline-corpus.jsonl"))
    args = ap.parse_args()

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    records, stats = [], {"files_seen": 0, "files_used": 0, "repos": {},
                          "skipped_license": 0, "skipped_parse": 0,
                          "skipped_dupe": 0, "fetched_at": now}

    def add_text(text, repo, path, blob_sha, lic, ref):
        stats["files_seen"] += 1
        sha = hashlib.sha256(text.encode()).hexdigest()
        if sha in stats.setdefault("_shas", set()):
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

    # own corpus first (clean license)
    for repo, base in (("local/tony-projects", Path("/home/tony/tony-projects/.github/workflows")),
                       ("local/chaba", Path("/home/tony/CascadeProjects/chaba/.github/workflows"))):
        if base.is_dir():
            for f in sorted(base.glob("*.y*ml")):
                add_text(f.read_text(encoding="utf-8", errors="replace"), repo,
                         str(f.name), "", "own", "working-tree")
    if not args.local_only:
        picks = search_files(["path:.github/workflows extension:yml",
                              "path:.github/workflows extension:yaml"],
                             args.max_files, args.max_per_repo)
        cache = {}
        for p in picks:
            owner = p["repo"]
            info = fetch_repo(owner, cache)
            if not info:
                stats["skipped_repo_info"] = stats.get("skipped_repo_info", 0) + 1
                continue
            if info["license"] not in ALLOWED:
                stats["skipped_license"] += 1
                continue
            try:
                d = gh_json(f"repos/{owner}/contents/{p['path']}?ref={info['branch']}")
                text = base64.b64decode(d["content"]).decode("utf-8", errors="replace")
            except (RuntimeError, KeyError, ValueError):
                stats["skipped_parse"] += 1
                continue
            add_text(text, owner, p["path"], p["blob_sha"], info["license"], info["branch"])

    stats.pop("_shas")
    Path(args.out).write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in records))
    (ROOT / "pipeline-corpus-stats.json").write_text(
        json.dumps(stats, indent=2, sort_keys=True) + "\n")
    gold = {}
    for r in records:
        gold[r["gold_block"]] = gold.get(r["gold_block"], 0) + 1
    print(json.dumps({"records": len(records), "files_used": stats["files_used"],
                      "repos": len(stats["repos"]),
                      "skipped": {k: stats[k] for k in
                                  ("skipped_license", "skipped_parse", "skipped_dupe")},
                      "gold_top": sorted(gold.items(), key=lambda kv: -kv[1])[:12]},
                     indent=2))


if __name__ == "__main__":
    main()
