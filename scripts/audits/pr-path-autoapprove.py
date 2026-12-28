#!/usr/bin/env python3
"""pr-path-autoapprove.py — approve open PRs whose diff touches only
low-risk paths, so armed auto-merge can land them without a human click.

This is the missing half of the merge pipeline: pr-auto-merge.py arms
squash auto-merge, ci-gate enforces checks, but the ruleset's required
approving review still needs a *non-author* identity. GITHUB_TOKEN
approvals do not count, and every fleet PR is authored by tonezzz — so
this script must run with a credential that is NOT tonezzz:

  (a) machine-user PAT  -> AUTO_APPROVE_TOKEN env or
      ~/.config/secrets/auto-approve.env (AUTO_APPROVE_TOKEN=...)
  (b) GitHub App        -> not yet implemented; drop APP creds into the
      same env file format and extend resolve_token() when created.

Until a non-tonyzzz credential exists the script resolves the fleet
.github-mcp token as a last resort — approvals then fail with GitHub's
self-approval 422 and are counted, never silently passed.

Allowlist (fail-closed — anything outside it skips the PR):
  docs/**, **/*.md, reports/**, scripts/devin/rust-bench/**,
  scripts/devin/runner-tooling.manifest.json

State: ~/.local/state/pr-path-autoapprove.json records the head sha we
approved per PR so re-runs don't re-approve the same diff; a new push
gets re-evaluated (and re-approved if still allowlisted).

Usage: pr-path-autoapprove.py [--repo owner/name] [--dry-run]
Env:   PR_PATH_AUTOAPPROVE_REPO (default tonezzz/chaba),
       AUTO_APPROVE_TOKEN, PR_AUTOAPPROVE_STATE
"""
import fnmatch
import json
import os
import sys
import urllib.request
import urllib.error
from pathlib import Path

API = "https://api.github.com"
TOKEN_FILES = ("auto-approve.env", "github-mcp.env", "github-mcp-new.env")
TOKEN_KEYS = ("AUTO_APPROVE_TOKEN", "GH_TOKEN", "GITHUB_TOKEN",
              "GITHUB_ACCESS_TOKEN", "GITHUB_PERSONAL_ACCESS_TOKEN")
GH_TIMEOUT = int(os.environ.get("PR_AUTOAPPROVE_TIMEOUT", "60"))
MAX_FILE_PAGES = 3  # 300 files — beyond that we refuse to judge the diff

ALLOWLIST = (
    "docs/**",
    "*.md",  # fnmatch '*' crosses '/', so this covers nested markdown too
    "reports/**",
    "scripts/devin/rust-bench/**",
    "scripts/devin/runner-tooling.manifest.json",
)


def resolve_token():
    for k in ("AUTO_APPROVE_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(k):
            return os.environ[k], "env"
    secrets = Path.home() / ".config" / "secrets"
    for fname in TOKEN_FILES:
        try:
            for line in (secrets / fname).read_text().splitlines():
                if "=" not in line or line.lstrip().startswith("#"):
                    continue
                k, v = line.split("=", 1)
                if k.strip() in TOKEN_KEYS and v.strip():
                    return v.strip().strip('"').strip("'"), fname
        except OSError:
            continue
    return None, None


def _request(url, token, payload=None, method=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data,
                                 method=method or ("POST" if payload is not None else "GET"))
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


def token_login(token):
    me = _request(f"{API}/user", token)
    return me.get("login")


def open_prs(token, repo):
    prs, page = [], 1
    while True:
        batch = _request(
            f"{API}/repos/{repo}/pulls?state=open&per_page=100&page={page}",
            token)
        if isinstance(batch, dict) and "_http_error" in batch:
            raise RuntimeError(f"list PRs failed: {json.dumps(batch)[:300]}")
        if not batch:
            break
        prs.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return prs


def pr_files(token, repo, number):
    """All changed filenames, or None when the diff is too big to judge."""
    files, page = [], 1
    while page <= MAX_FILE_PAGES:
        batch = _request(
            f"{API}/repos/{repo}/pulls/{number}/files"
            f"?per_page=100&page={page}", token)
        if isinstance(batch, dict) and "_http_error" in batch:
            return None
        if not batch:
            return files
        files.extend(f["filename"] for f in batch)
        if len(batch) < 100:
            return files
        page += 1
    return None  # >300 files — refuse to approve blind


def allowlisted(files):
    return all(any(fnmatch.fnmatch(f, pat) for pat in ALLOWLIST)
               for f in files)


def approved_at_head(token, repo, number, head_sha):
    reviews = _request(f"{API}/repos/{repo}/pulls/{number}/reviews?per_page=100",
                       token)
    if not isinstance(reviews, list):
        return False
    return any(r.get("state") == "APPROVED"
               and (r.get("commit_id") or "") == head_sha for r in reviews)


def approve(token, repo, number, head_sha):
    return _request(f"{API}/repos/{repo}/pulls/{number}/reviews", token,
                    {"event": "APPROVE",
                     "body": "Auto-approved: diff touches only low-risk "
                             "paths (docs/markdown/reports/rust-bench/"
                             "manifest). Required checks still gate merge."})


def load_state():
    p = Path(os.environ.get(
        "PR_AUTOAPPROVE_STATE",
        Path.home() / ".local/state/pr-path-autoapprove.json"))
    try:
        return json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(state):
    p = Path(os.environ.get(
        "PR_AUTOAPPROVE_STATE",
        Path.home() / ".local/state/pr-path-autoapprove.json"))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, indent=1, sort_keys=True))


def main():
    args = sys.argv[1:]
    dry = "--dry-run" in args
    repo = os.environ.get("PR_PATH_AUTOAPPROVE_REPO", "tonezzz/chaba")
    if "--repo" in args:
        repo = args[args.index("--repo") + 1]

    token, source = resolve_token()
    if not token:
        print("pr-path-autoapprove: no token (AUTO_APPROVE_TOKEN env or "
              "~/.config/secrets/auto-approve.env)", file=sys.stderr)
        return 1
    me = token_login(token)
    if not me:
        print("pr-path-autoapprove: token identity lookup failed",
              file=sys.stderr)
        return 1
    print(f"pr-path-autoapprove {repo}: acting as {me} (token: {source})")

    state = load_state()
    approved, skipped, failed = 0, 0, 0
    for pr in open_prs(token, repo):
        number, title = pr["number"], pr["title"][:60]
        label = f"#{number} {title}"
        if pr.get("draft"):
            skipped += 1
            continue
        head = (pr.get("head") or {}).get("sha", "")
        author = ((pr.get("user") or {}).get("login") or "")
        key = f"{repo}#{number}"
        if state.get(key) == head:
            skipped += 1
            continue
        files = pr_files(token, repo, number)
        if files is None:
            print(f"SKIP {label}: diff too large to audit")
            skipped += 1
            continue
        if author == me:
            print(f"SKIP {label}: authored by token identity {me} "
                  "(self-approval cannot count)")
            skipped += 1
            continue
        if not files or not allowlisted(files):
            skipped += 1
            continue
        if approved_at_head(token, repo, number, head):
            state[key] = head
            skipped += 1
            continue
        if dry:
            print(f"[dry-run] would approve {label} "
                  f"({len(files)} file(s), all allowlisted)")
            approved += 1
            continue
        res = approve(token, repo, number, head)
        if res.get("_http_error"):
            failed += 1
            print(f"FAIL approve {label}: {res.get('_http_error')} "
                  f"{res.get('_body', '')[:200]}")
        else:
            state[key] = head
            approved += 1
            print(f"approved {label} ({len(files)} allowlisted file(s))")

    save_state(state)
    print(f"pr-path-autoapprove {repo}: approved={approved} "
          f"skipped={skipped} failed={failed}"
          + (" (dry-run)" if dry else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
