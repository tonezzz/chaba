#!/usr/bin/env python3
"""pr-auto-merge.py — arm GitHub auto-merge (squash) on open PRs.

GitHub auto-merge is per-PR: someone must enable it before an approved +
green PR merges itself. Devin's Autoapprover only approves — it never
enables auto-merge — so without this janitor every PR still needs a human
click. This script closes that gap: every run lists open non-draft PRs
and calls enablePullRequestAutoMerge on any that don't have it armed.

Approval + required checks remain the real gates — arming auto-merge on
a PR changes nothing until those pass. Drafts are skipped (arm them after
marking ready; the next run picks them up).

Token resolution mirrors gh-runs-watch.py / ci-master-transition-watch.py:
GH_TOKEN/GITHUB_TOKEN env, else ~/.config/secrets/github-mcp*.env.

Usage: pr-auto-merge.py [--repo owner/name] [--dry-run]
Env:   PR_AUTO_MERGE_REPO (default tonezzz/chaba),
       PR_AUTO_MERGE_METHOD (default SQUASH)
"""
import json
import os
import sys
import urllib.request
import urllib.error
from pathlib import Path

API = "https://api.github.com"
TOKEN_FILES = ("github-mcp.env", "github-mcp-new.env")
TOKEN_KEYS = ("GH_TOKEN", "GITHUB_TOKEN", "GITHUB_ACCESS_TOKEN",
              "GITHUB_PERSONAL_ACCESS_TOKEN")
GH_TIMEOUT = int(os.environ.get("PR_AUTO_MERGE_TIMEOUT", "60"))


def resolve_github_token():
    for k in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(k):
            return os.environ[k]
    secrets = Path.home() / ".config" / "secrets"
    for fname in TOKEN_FILES:
        try:
            for line in (secrets / fname).read_text().splitlines():
                if "=" not in line or line.lstrip().startswith("#"):
                    continue
                k, v = line.split("=", 1)
                if k.strip() in TOKEN_KEYS and v.strip():
                    return v.strip().strip('"').strip("'")
        except OSError:
            continue
    return None


def _request(url, token, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if payload is not None else "GET")
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=GH_TIMEOUT) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        body = e.read()[:400].decode("utf-8", "replace")
        return {"_http_error": e.code, "_body": body}


def graphql(token, query, variables=None):
    return _request(f"{API}/graphql", token,
                    {"query": query, "variables": variables or {}})


def open_prs(token, repo):
    owner, name = repo.split("/", 1)
    q = """query($owner:String!,$name:String!){
      repository(owner:$owner,name:$name){
        pullRequests(states:OPEN,first:100){
          nodes{ id number title isDraft
                 autoMergeRequest{ enabledAt mergeMethod } } } } }"""
    res = graphql(token, q, {"owner": owner, "name": name})
    if res.get("errors") or "_http_error" in res:
        raise RuntimeError(f"graphql list failed: {json.dumps(res)[:300]}")
    return res["data"]["repository"]["pullRequests"]["nodes"]


def enable_auto_merge(token, pr_id, method):
    q = """mutation($id:ID!,$method:PullRequestMergeMethod!){
      enablePullRequestAutoMerge(input:{pullRequestId:$id,mergeMethod:$method}){
        pullRequest{ number autoMergeRequest{ enabledAt mergeMethod } } } }"""
    return graphql(token, q, {"id": pr_id, "method": method})


def main():
    args = sys.argv[1:]
    dry = "--dry-run" in args
    repo = os.environ.get("PR_AUTO_MERGE_REPO", "tonezzz/chaba")
    if "--repo" in args:
        repo = args[args.index("--repo") + 1]
    method = os.environ.get("PR_AUTO_MERGE_METHOD", "SQUASH")

    token = resolve_github_token()
    if not token:
        print("pr-auto-merge: no GitHub token (env or github-mcp*.env)",
              file=sys.stderr)
        return 1

    prs = open_prs(token, repo)
    armed, skipped_draft, skipped_armed, failed = 0, 0, 0, 0
    for pr in prs:
        label = f"#{pr['number']} {pr['title'][:60]}"
        if pr["isDraft"]:
            skipped_draft += 1
            continue
        if pr.get("autoMergeRequest"):
            skipped_armed += 1
            continue
        if dry:
            print(f"[dry-run] would arm auto-merge ({method}) on {label}")
            armed += 1
            continue
        res = enable_auto_merge(token, pr["id"], method)
        if res.get("errors") or "_http_error" in res:
            failed += 1
            print(f"WARN arm failed {label}: {json.dumps(res)[:300]}")
        else:
            armed += 1
            print(f"armed auto-merge ({method}) on {label}")

    print(f"pr-auto-merge {repo}: open={len(prs)} armed={armed} "
          f"already={skipped_armed} draft={skipped_draft} failed={failed}"
          + (" (dry-run)" if dry else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
