#!/usr/bin/env python3
"""superseded-branch-audit.py — content-diff audit of unmerged branches.

Closes the gap in devin-dispatch-prune (card
superseded-branch-audit-content-diff-vs-552ebf): the weekly prune keys on
rev-count ancestry (`git merge-base --is-ancestor` / `branch --merged`), so a
branch whose only commits' *content* already landed on the default branch via
a different PR (squash/rebase/cherry-pick — e.g. chaba-wt-nemotron-offload,
superseded by PR #297) reports "unmerged" forever and slips through every
prune cycle.

Phase 1 is REPORT-ONLY: nothing here deletes branches, removes worktrees, or
mutates refs. For every repo in the dispatch whitelist
($DISPATCH_DIR/repos.conf — the same table devin-dispatch and
devin-dispatch-prune read) it audits each local branch and each
refs/remotes/origin/* head that is NOT an ancestor of origin/<default>,
plus detached dispatch-wt-* worktrees whose HEAD is unmerged, and classifies:

  merged               — ancestor of origin/<default> (rev-count says done)
  superseded-by-content— every change the ref introduces is already in
                         origin/<default>, proven two ways:
                           * tree-merge  — `git merge-tree --write-tree`
                                            of ref into base yields a tree
                                            identical to base^{tree}
                                            (covers squash/rebase where
                                            individual patch-ids differ)
                           * patch-id    — every diff-bearing ahead commit
                                            has a patch-id-equivalent in
                                            the newest --upstream-scan
                                            commits of base (bounded
                                            re-implementation of the
                                            `git cherry` test — cherry
                                            recomputes upstream patch-ids
                                            per ref and is too slow on
                                            long-diverged branches)
  genuinely-unmerged   — content NOT in master (or merge conflicts)
  dirty-worktree       — the ref is checked out in a worktree with
                         uncommitted changes; reported separately because
                         phase-2 removal must never touch it

Branches checked out in a worktree guarded by an active devin-task-*
unit (systemd --user on Linux, launchd gui/<uid> on macOS — same probes as
dispatch-wt-sweep.py) are flagged in_use:true. That flag is advisory in
phase 1; phase 2 must treat it as a hard gate.

Evidence: for superseded candidates the report lists the ref's own commits
and, when resolvable within --upstream-scan commits of upstream history,
the upstream commit(s) whose patch-id matches (subject often carries the
(#PR) suffix). The tree-merge method additionally verifies the combined
branch diff's patch-id against upstream to name a squash-merge commit.

Outputs (reports/ are gitignored — safe to write inside any checkout):
  <out>/latest.json   — full machine-readable audit
  <out>/latest.md     — human digest: superseded candidates + evidence

Usage:
  superseded-branch-audit.py                 # audit all whitelisted repos
  superseded-branch-audit.py --repo chaba    # one repo
  superseded-branch-audit.py --local-only    # skip refs/remotes/origin/*
  superseded-branch-audit.py --no-fetch      # use last-fetched refs only

Env: DISPATCH_DIR (task registry + repos.conf dir), WT_GLOB (worktree glob
for detached-tree detection, default ~/CascadeProjects/dispatch-wt-*),
BRANCH_AUDIT_OUT (output dir override), BRANCH_AUDIT_MAX_RUNTIME (global
run budget in seconds, default 1200 — under the unit's
TimeoutStartSec=1800; refs not reached in time are marked
class=skipped/method=deadline and partial latest.{json,md} is still
written).
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Same built-in fallback table as devin-dispatch-prune.sh.
FALLBACK_REPOS = [
    ("chaba", "~/CascadeProjects/chaba", "master"),
    ("ada-voice", "~/CascadeProjects/ada-voice", "main"),
    ("sunsynk-card", "~/CascadeProjects/sunsynk-power-flow-card", "main"),
    ("mddb-fork", "~/CascadeProjects/mddb-fork", "main"),
]

EVIDENCE_FILES = ("meta.json", "events.jsonl", "usage.json",
                  "verdict.json", "exit_code")
DEFAULT_OUT = Path(__file__).resolve().parents[2] / "reports" / "branch-audit"


def sh(args: list, timeout: int = 60, cwd: str | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, capture_output=True, text=True,
                              timeout=timeout, cwd=cwd)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(args, 124, "", str(e))


def git(repo: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return sh(["git", "-C", str(repo), *args], timeout=timeout)


# --- repos whitelist --------------------------------------------------------

def _dedupe_repo_paths(rows: list[tuple[str, Path, str]]
                       ) -> list[tuple[str, Path, str]]:
    """Drop rows whose path was already listed — legacy aliases (ada-pi ->
    ada-voice in the bundled fallback) otherwise audit the same checkout
    twice and double the ref workload on hosts without repos.conf."""
    seen: set[str] = set()
    out = []
    for row in rows:
        key = os.path.realpath(str(row[1]))
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def load_repos(conf: Path | None) -> list[tuple[str, Path, str]]:
    """(name, path, default_branch) rows — mirrors devin-dispatch-prune.sh."""
    conf = conf or Path(os.environ.get(
        "DISPATCH_DIR", "~/.local/share/devin-dispatch")) / "repos.conf"
    conf = Path(conf).expanduser()
    rows = []
    if conf.is_file():
        for line in conf.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            name, path = parts[0], Path(parts[1]).expanduser()
            branch = parts[2] if len(parts) > 2 else ""
            if branch.startswith("#"):
                branch = ""
            rows.append((name, path, branch or "master"))
        if rows:
            return _dedupe_repo_paths(rows)
    # Fallback: the repo's own dispatch-repos.conf (5th repo included),
    # then the prune script's built-in 4.
    bundled = Path(__file__).resolve().parents[1] / "devin" / "dispatch-repos.conf"
    if bundled.is_file():
        for line in bundled.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            branch = parts[2] if len(parts) > 2 else ""
            if branch.startswith("#"):
                branch = ""
            rows.append((parts[0], Path(parts[1]).expanduser(),
                         branch or "master"))
        if rows:
            return _dedupe_repo_paths(rows)
    return _dedupe_repo_paths(
        [(n, Path(p).expanduser(), b) for n, p, b in FALLBACK_REPOS])


# --- worktree / protection maps --------------------------------------------

def worktree_map(repo: Path) -> tuple[dict, dict, dict]:
    """branch -> {path, locked}; detached path -> head sha (WT_GLOB only)."""
    wt_of_branch: dict[str, dict] = {}
    detached: dict[str, str] = {}
    glob_pat = os.environ.get(
        "WT_GLOB", "~/CascadeProjects/dispatch-wt-*")
    pat = os.path.expanduser(glob_pat)
    base_dir = os.path.dirname(pat.rstrip("*")) or str(Path.home() / "CascadeProjects")

    r = git(repo, "worktree", "list", "--porcelain", timeout=30)
    if r.returncode != 0:
        return wt_of_branch, detached, {}
    cur = None
    for line in (r.stdout or "").splitlines() + [""]:
        if line.startswith("worktree "):
            cur = {"path": line[len("worktree "):], "locked": False,
                   "branch": "", "detached": False, "head": ""}
        elif cur is not None and line.startswith("HEAD "):
            cur["head"] = line[5:]
        elif cur is not None and line.startswith("branch refs/heads/"):
            cur["branch"] = line[len("branch refs/heads/"):]
        elif cur is not None and line == "detached":
            cur["detached"] = True
        elif cur is not None and line.startswith("locked"):
            cur["locked"] = True
        elif line == "" and cur is not None:
            if cur["branch"]:
                wt_of_branch[cur["branch"]] = cur
            elif cur["detached"] and fnmatch.fnmatch(
                    cur["path"], pat):
                detached[cur["path"]] = {"head": cur["head"],
                                         "locked": cur["locked"]}
            cur = None
    return wt_of_branch, detached, {}


def _launchd_active(task_id: str) -> bool:
    """macOS twin of the systemctl probe (see dispatch-wt-sweep.py)."""
    if shutil.which("launchctl") is None:
        return True  # cannot prove safe -> treat as active
    base = f"devin-task-{task_id}"
    cands = {base}
    ldir = Path.home() / ".local/share/runner-agent/launchd"
    try:
        for p in ldir.glob(f"{base}*.plist"):
            name = p.name[:-len(".plist")]
            if name == base or re.fullmatch(
                    re.escape(base) + r"-fu\d+", name):
                cands.add(name)
    except OSError:
        pass
    for unit in sorted(cands):
        r = sh(["launchctl", "print", f"gui/{os.getuid()}/{unit}"],
               timeout=15)
        if r.returncode != 0:
            continue
        out = r.stdout or ""
        m = re.search(r"(?m)^\s*pid\s*=\s*(\d+)", out)
        if m and int(m.group(1)) > 0:
            return True
        m = re.search(r"(?m)^\s*state\s*=\s*(\S+)", out)
        if m and m.group(1) == "running":
            return True
    return False


def active_task_ids() -> set[str]:
    """Task ids with a live devin-task-* unit (systemd user or launchd)."""
    ids: set[str] = set()
    if sys.platform == "darwin":
        # Enumerate registered task plists, then probe each (bounded).
        ldir = Path.home() / ".local/share/runner-agent/launchd"
        try:
            for p in ldir.glob("devin-task-*.plist"):
                name = p.name[:-len(".plist")]
                tid = name[len("devin-task-"):]
                tid = re.sub(r"-fu\d+$", "", tid)
                if tid and _launchd_active(tid):
                    ids.add(tid)
        except OSError:
            pass
        return ids
    if shutil.which("systemctl"):
        r = sh(["systemctl", "--user", "list-units", "devin-task-*",
                "--state=active,activating", "--no-legend", "--plain"],
               timeout=15)
        for ln in (r.stdout or "").splitlines():
            unit = ln.split()[0].removesuffix(".service") if ln.split() else ""
            if unit.startswith("devin-task-"):
                ids.add(re.sub(r"-fu\d+$", "",
                               unit[len("devin-task-"):]))
    return ids


def protected_worktrees(ids: set[str], dispatch_dir: Path) -> set[str]:
    """Worktree paths bound to live task units — name-derived + registry."""
    prot: set[str] = set()
    for tid in ids:
        prot.add(str(Path.home() / "CascadeProjects" / f"dispatch-wt-{tid}"))
        meta = dispatch_dir / "tasks" / tid / "meta.json"
        try:
            wt = json.loads(meta.read_text()).get("worktree") or ""
            if wt:
                prot.add(str(Path(wt).expanduser()))
        except Exception:
            pass
    return prot


# --- classification ----------------------------------------------------------

def rev_list(repo: Path, base: str, ref: str) -> list[str]:
    r = git(repo, "rev-list", "--reverse", f"{base}..{ref}", timeout=120)
    if r.returncode != 0:
        return []
    return [ln for ln in r.stdout.splitlines() if ln.strip()]


def branch_commits(repo: Path, base: str, ref: str,
                   cap: int = 50) -> list[dict]:
    """Ahead commits newest-first (tip first) with subjects."""
    r = git(repo, "log", "--format=%H%x09%s", f"-n{cap}",
            ref, "--not", base, timeout=60)
    out = []
    for ln in (r.stdout or "").splitlines():
        sha, _, subj = ln.partition("\t")
        out.append({"sha": sha, "subject": subj})
    return out


def commit_patch(repo: Path, sha: str) -> tuple[str, bool]:
    """(patch-id, has_diff) for one commit. has_diff=False for empty
    commits and merges (combined diff is empty) — neutral, not evidence."""
    r = git(repo, "show", "--format=", "--no-ext-diff", sha, timeout=60)
    if r.returncode != 0 or not r.stdout.strip():
        return "", False
    p = subprocess.run(["git", "patch-id", "--stable"],
                       input=r.stdout, capture_output=True, text=True,
                       timeout=30)
    pid = p.stdout.split()[0] if p.returncode == 0 and p.stdout.strip() else ""
    return pid, True


def patch_id(repo: Path, diff_args: list[str]) -> str:
    """patch-id of `git diff <args>` output (empty on failure)."""
    d = git(repo, *diff_args, timeout=120)
    if d.returncode != 0 or not d.stdout:
        return ""
    p = subprocess.run(["git", "patch-id", "--stable"],
                       input=d.stdout, capture_output=True, text=True,
                       timeout=60)
    if p.returncode != 0 or not p.stdout.strip():
        return ""
    return p.stdout.split()[0]


def build_upstream_pid_map(repo: Path, base: str, cap: int,
                           deadline: float) -> dict[str, dict]:
    """patch-id -> {sha, subject} for the newest `cap` commits reachable
    from base. Built ONCE per repo and shared by every ref — this is what
    keeps the audit fast: `git cherry` recomputes upstream patch-ids per
    ref and blows up on long-diverged branches."""
    r = git(repo, "log", "--format=%H%x09%s", f"-n{cap}", base,
            timeout=120)
    out: dict[str, dict] = {}
    for ln in (r.stdout or "").splitlines():
        if time.time() > deadline:
            break
        sha, _, subj = ln.partition("\t")
        pid, has_diff = commit_patch(repo, sha)
        if pid:
            out.setdefault(pid, {"sha": sha, "subject": subj})
    return out


def pid_map_for(ctx: dict, repo: Path, base: str) -> dict[str, dict]:
    """Lazy per-repo upstream patch-id map (ctx carries the cache)."""
    if ctx.get("pid_map") is None:
        ctx["pid_map"] = build_upstream_pid_map(
            repo, base, ctx["upstream_scan"], ctx["deadline"])
    return ctx["pid_map"]


def merge_tree_is_noop(repo: Path, base: str, ref: str) -> tuple[bool, str]:
    """True when merging ref into base yields base's own tree — i.e. every
    change ref introduces is already in base (squash/rebase-safe test).
    Returns (result, detail): result in {noop, differs, conflict,
    unsupported, error}."""
    # Feature-detect once per call is cheap enough; git >= 2.38 required.
    base_tree = git(repo, "rev-parse", "--verify", f"{base}^{{tree}}",
                    timeout=30)
    if base_tree.returncode != 0:
        return False, "error:base-tree"
    want = base_tree.stdout.strip()
    r = git(repo, "merge-tree", "--write-tree", base, ref, timeout=120)
    if r.returncode not in (0, 1):
        err = (r.stderr or r.stdout or "").strip()[:120]
        if "unknown option" in err or "usage" in err.lower():
            return False, "unsupported"
        return False, f"error:{err}"
    got = (r.stdout or "").splitlines()[0].strip() if r.stdout else ""
    if r.returncode == 1:
        return False, "conflict"
    if got == want:
        return True, "noop"
    return False, "differs"


def dirty_status(wt_path: str) -> bool | None:
    """True=dirty, False=clean, None=unreadable (fail-safe -> dirty)."""
    if not wt_path or not Path(wt_path).is_dir():
        return False
    r = git(Path(wt_path), "status", "--porcelain=v1", timeout=60)
    if r.returncode != 0:
        return None
    return bool((r.stdout or "").strip())


def extract_pr(subject: str) -> int | None:
    m = re.search(r"\(#(\d+)\)", subject or "")
    return int(m.group(1)) if m else None


def patch_equiv_evidence(repo: Path, base: str, ref: str, ahead: int,
                         ctx: dict) -> tuple[bool, list, str]:
    """Per-commit patch-id equivalence test (the 'git cherry' class of
    proof, bounded): every non-empty ahead commit must have a patch-id
    present in the shared upstream map. Returns (all_matched, evidence,
    note); evidence lists the upstream hits that DID resolve even when
    all_matched is False. Merges and empty commits are neutral; branches
    with merge commits or more than ctx['max_patch_commits'] ahead commits
    are skipped — the tree-merge test stays the authority there."""
    if ahead > ctx["max_patch_commits"]:
        return False, [], f"ahead>{ctx['max_patch_commits']} — patch scan skipped"
    merges = git(repo, "rev-list", "--count", "--merges",
                 f"{base}..{ref}", timeout=60)
    if merges.returncode == 0 and (merges.stdout or "0").strip() != "0":
        return False, [], "merge commits present — patch scan skipped"
    shas = [ln for ln in (git(repo, "rev-list", f"{base}..{ref}",
                           timeout=120).stdout or "").splitlines()
            if ln.strip()]
    required: dict[str, str] = {}   # pid -> branch sha
    unmatched_diff = 0
    _rd = ctx.get("run_deadline")
    run_deadline = _rd if _rd is not None else float("inf")
    for sha in shas:
        if time.time() > run_deadline:
            return False, [], "run deadline exceeded"
        pid, has_diff = commit_patch(repo, sha)
        if not has_diff:
            continue  # empty commit / merge — neutral
        if not pid:
            unmatched_diff += 1
            continue
        required[pid] = sha
    if unmatched_diff:
        return False, [], \
            f"{unmatched_diff} commit(s) with unresolvable patch-id"
    if not required:
        return False, [], "no diff-bearing ahead commits"
    ups = pid_map_for(ctx, repo, base)
    evidence = []
    missing = 0
    for pid, sha in required.items():
        hit = ups.get(pid)
        if hit:
            evidence.append({**hit, "via": "patch-id",
                             "branch_commit": sha})
        else:
            missing += 1
    return missing == 0, evidence, ""


def classify_ref(repo_name: str, repo: Path, base: str, ref: str,
                 scope: str, wt: dict | None, prot: set[str],
                 ctx: dict) -> dict:
    entry = {
        "repo": repo_name, "ref": ref, "scope": scope,
        "base": base,
    }
    # ancestor test
    anc = git(repo, "merge-base", "--is-ancestor", ref, base, timeout=60)
    ahead = int((git(repo, "rev-list", "--count", f"{base}..{ref}",
                     timeout=60).stdout or "0").strip() or 0)
    entry["ahead"] = ahead
    entry["merged_by_ancestry"] = anc.returncode == 0

    if wt is not None:
        entry["worktree"] = wt["path"]
        entry["worktree_locked"] = bool(wt.get("locked"))
        entry["in_use"] = wt["path"] in prot
        dirty = dirty_status(wt["path"])
        entry["dirty"] = dirty is not False  # None -> treat as dirty
        entry["dirty_unreadable"] = dirty is None
    else:
        entry["worktree"] = None
        entry["worktree_locked"] = False
        entry["in_use"] = False
        entry["dirty"] = False
        entry["dirty_unreadable"] = False

    commits = branch_commits(repo, base, ref)
    entry["commits"] = commits
    entry["commit_count"] = int(
        (git(repo, "rev-list", "--count", f"{base}..{ref}",
             timeout=60).stdout or "0").strip() or 0)

    if anc.returncode == 0 or ahead == 0:
        entry["class"] = "merged"
        entry["method"] = "ancestry"
        if entry["dirty"]:
            entry["content_class"] = "merged"
            entry["class"] = "dirty-worktree"
        return entry

    # --- content tests -----------------------------------------------------
    # 1) tree-merge: merging ref into base yields base's own tree => every
    #    change is already there (squash/rebase-proof, one git call).
    noop, detail = merge_tree_is_noop(repo, base, ref)
    entry["merge_tree"] = detail

    method = ""
    evidence: list[dict] = []
    note = ""

    if noop:
        method = "tree-merge"
        # try to name the landing commit via the combined-diff patch-id,
        # then enrich with per-commit upstream matches when resolvable
        mb = git(repo, "merge-base", base, ref, timeout=60).stdout.strip()
        cpid = patch_id(repo, ["diff", mb, ref]) if mb else ""
        if cpid:
            hit = pid_map_for(ctx, repo, base).get(cpid)
            if hit:
                evidence.append({**hit, "via": "combined-patch-id"})
        pm, pev, _ = patch_equiv_evidence(repo, base, ref, ahead, ctx)
        seen = {e.get("sha") for e in evidence}
        evidence += [e for e in pev if e.get("sha") not in seen]
    elif detail == "conflict":
        note = "merge into base conflicts — content differs"
    elif detail == "unsupported":
        note = "git merge-tree --write-tree unsupported (<2.38)"
    else:
        # per-commit patch-id equivalence (cherry-pick/rebase landings
        # where the merge itself differs)
        pm, pev, pnote = patch_equiv_evidence(repo, base, ref, ahead, ctx)
        if pm:
            method = "patch-id"
            evidence = pev
        elif pnote:
            note = pnote

    if method:
        entry["class"] = "superseded-by-content"
        entry["method"] = method
    else:
        entry["class"] = "genuinely-unmerged"
        entry["method"] = "none"
    entry["superseded_by"] = evidence
    if note:
        entry["note"] = note
    for ev in entry["superseded_by"]:
        ev["pr"] = extract_pr(ev.get("subject", ""))

    # dirty worktree overrides the reported class (phase-2 hard gate)
    if entry["dirty"]:
        entry["content_class"] = entry["class"]
        entry["class"] = "dirty-worktree"
    return entry


# --- report ------------------------------------------------------------------

def render_digest(report: dict) -> str:
    lines = []
    lines.append("# Superseded-branch audit")
    lines.append("")
    lines.append(f"- host: `{report['host']}`")
    lines.append(f"- generated: {report['generated_at']}")
    lines.append(f"- git: `{report.get('git_version', '?')}`")
    s = report["summary"]
    lines.append(f"- repos audited: {s['repos']}  branches/refs: {s['refs']}  "
                 f"errors: {s['errors']}")
    lines.append("")
    lines.append("| class | count |")
    lines.append("|---|---|")
    for k in ("merged", "superseded-by-content", "genuinely-unmerged",
              "dirty-worktree", "skipped"):
        lines.append(f"| {k} | {s['classes'].get(k, 0)} |")
    lines.append("")

    sup = [b for r in report["repos"] for b in r["branches"]
           if b["class"] == "superseded-by-content"]
    if sup:
        lines.append("## Superseded-by-content candidates")
        lines.append("")
        for b in sup:
            wt = f" (wt: `{b.get('worktree')}`)" if b.get("worktree") else ""
            dirty = " **DIRTY**" if b.get("dirty") else ""
            inuse = " **IN-USE**" if b.get("in_use") else ""
            lines.append(f"### `{b['repo']}:{b['ref']}`{wt}{dirty}{inuse}")
            lines.append("")
            lines.append(f"- method: `{b.get('method')}`  "
                         f"ahead: {b['ahead']} commits  "
                         f"scope: {b['scope']}")
            for c in b.get("commits", [])[:10]:
                lines.append(f"  - branch `{c['sha'][:10]}` {c['subject']}")
            if len(b.get("commits", [])) > 10:
                lines.append(f"  - … +{len(b['commits']) - 10} more")
            for ev in b.get("superseded_by", []):
                pr = f" (PR #{ev['pr']})" if ev.get("pr") else ""
                lines.append(f"  - superseded by `{ev['sha'][:10]}` "
                             f"{ev.get('subject', '')}{pr} "
                             f"[{ev.get('via', '')}]")
            if not b.get("superseded_by"):
                lines.append("  - evidence: merge into base is a tree no-op "
                             "(content already in base; upstream commit not "
                             "resolved within scan cap)")
            if b.get("note"):
                lines.append(f"  - note: {b['note']}")
            lines.append("")

    ung = [b for r in report["repos"] for b in r["branches"]
           if b["class"] == "genuinely-unmerged"]
    if ung:
        lines.append("## Genuinely unmerged")
        lines.append("")
        lines.append("| repo | ref | ahead | worktree | last commit |")
        lines.append("|---|---|---|---|---|")
        for b in sorted(ung, key=lambda x: (x["repo"], x["ref"])):
            last = (b.get("commits") or [{}])[-1].get("subject", "")[:60]
            lines.append(f"| {b['repo']} | `{b['ref']}` | {b['ahead']} | "
                         f"{b.get('worktree') or '—'} | {last} |")
        lines.append("")

    dirty = [b for r in report["repos"] for b in r["branches"]
             if b["class"] == "dirty-worktree"]
    if dirty:
        lines.append("## Dirty worktrees (never touch)")
        lines.append("")
        for b in dirty:
            cc = b.get("content_class", "?")
            lines.append(f"- `{b['repo']}:{b['ref']}` @ `{b.get('worktree')}` "
                         f"— content would be `{cc}`; has uncommitted changes")
        lines.append("")
    return "\n".join(lines)


def skipped_entry(repo_name: str, base: str, ref: str,
                  scope: str) -> dict:
    """Placeholder for a ref never reached before the run deadline —
    keeps the report complete-ish without spending git calls on it."""
    return {"repo": repo_name, "ref": ref, "scope": scope,
            "base": base, "class": "skipped", "method": "deadline",
            "note": "skipped: run deadline exceeded"}


def audit_repo(name: str, path: Path, default_branch: str,
               ids: set[str], dispatch_dir: Path,
               local_only: bool, no_fetch: bool,
               upstream_scan: int, max_patch_commits: int,
               run_deadline: float) -> dict:
    repo = {"name": name, "path": str(path), "default_branch": default_branch,
            "branches": [], "skipped": None}
    if not path.is_dir():
        repo["skipped"] = "path missing"
        return repo
    if git(path, "rev-parse", "--git-dir", timeout=15).returncode != 0:
        repo["skipped"] = "not a git repo"
        return repo
    if not no_fetch:
        git(path, "fetch", "-q", "origin", default_branch, timeout=90)
    base = f"origin/{default_branch}"
    if git(path, "rev-parse", "--verify", "--quiet", base,
           timeout=15).returncode != 0:
        repo["skipped"] = f"no {base} ref"
        return repo

    wt_of_branch, detached, _ = worktree_map(path)
    prot = protected_worktrees(ids, dispatch_dir)
    ctx = {"upstream_scan": upstream_scan,
           "max_patch_commits": max_patch_commits,
           "deadline": min(time.time() + 600, run_deadline),
           # per-repo evidence budget, capped by the global run deadline
           "run_deadline": run_deadline,  # global run budget
           "pid_map": None}

    # local branches (all refs/heads except the default branch itself)
    r = git(path, "for-each-ref", "--format=%(refname:short)",
            "refs/heads/", timeout=30)
    local_refs = [ref.strip() for ref in (r.stdout or "").splitlines()]
    local_refs = [ref for ref in local_refs if ref and ref != default_branch]
    for i, ref in enumerate(local_refs):
        if time.time() > run_deadline:
            repo["branches"].extend(
                skipped_entry(name, base, ref, "local")
                for ref in local_refs[i:])
            break
        wt = wt_of_branch.get(ref)
        repo["branches"].append(classify_ref(
            name, path, base, ref, "local", wt, prot, ctx))

    # detached dispatch worktrees (branch already gone)
    detached_items = list(detached.items())
    for di, (wt_path, info) in enumerate(detached_items):
        if time.time() > run_deadline:
            repo["branches"].extend(
                skipped_entry(name, base, f"detached@{p}", "worktree")
                for p, _ in detached_items[di:])
            break
        head = info["head"]
        if not head:
            continue
        anc = git(path, "merge-base", "--is-ancestor", head, base,
                  timeout=60)
        dirty = dirty_status(wt_path)
        if anc.returncode == 0:
            cls = {"repo": name, "ref": f"detached@{wt_path}",
                   "scope": "worktree", "base": base, "ahead": 0,
                   "merged_by_ancestry": True, "worktree": wt_path,
                   "worktree_locked": bool(info.get("locked")),
                   "in_use": wt_path in prot,
                   "dirty": dirty is not False,
                   "dirty_unreadable": dirty is None,
                   "commits": [], "commit_count": 0,
                   "class": "merged", "method": "ancestry"}
            if cls["dirty"]:
                cls["content_class"] = "merged"
                cls["class"] = "dirty-worktree"
            repo["branches"].append(cls)
            continue
        repo["branches"].append(classify_ref(
            name, path, base, head, "worktree",
            {"path": wt_path, "locked": bool(info.get("locked"))}, prot,
            ctx))
        repo["branches"][-1]["ref"] = f"detached@{wt_path}"
        repo["branches"][-1]["head"] = head

    # remote heads (origin/* except the default branch / HEAD symref)
    if not local_only:
        r = git(path, "for-each-ref",
                "--format=%(refname:short) %(symref)",
                "refs/remotes/origin/", timeout=30)
        remote_refs = []
        for ln in (r.stdout or "").splitlines():
            parts = ln.split()
            if not parts or len(parts) > 1 and parts[1]:
                continue  # symbolic ref (origin/HEAD)
            ref = parts[0]
            short = ref[len("origin/"):]
            if not short or short == default_branch:
                continue
            remote_refs.append(short)
        for i, short in enumerate(remote_refs):
            if time.time() > run_deadline:
                repo["branches"].extend(
                    skipped_entry(name, base, s, "remote")
                    for s in remote_refs[i:])
                break
            repo["branches"].append(classify_ref(
                name, path, base, f"origin/{short}", "remote",
                None, prot, ctx))
            repo["branches"][-1]["ref"] = short
    return repo


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repos-conf", type=Path, default=None,
                    help="repos.conf path (default $DISPATCH_DIR/repos.conf)")
    ap.add_argument("--repo", action="append", default=[],
                    help="limit to repo name(s); repeatable")
    ap.add_argument("--local-only", action="store_true",
                    help="skip refs/remotes/origin/* heads")
    ap.add_argument("--no-fetch", action="store_true",
                    help="use last-fetched origin refs (no network)")
    ap.add_argument("--upstream-scan", type=int, default=2000,
                    help="max upstream commits scanned once per repo for "
                         "patch-id evidence (default 2000)")
    ap.add_argument("--max-patch-commits", type=int, default=200,
                    help="skip per-commit patch-id proof for refs with "
                         "more ahead commits than this (default 200)")
    ap.add_argument("--max-runtime", type=float, default=None,
                    help="global run budget in seconds (default env "
                         "BRANCH_AUDIT_MAX_RUNTIME or 1200); refs not "
                         "reached in time are marked class=skipped and "
                         "partial output is still written")
    ap.add_argument("--out-dir", type=Path, default=None,
                    help="output dir (default reports/branch-audit under "
                         "the repo root; env BRANCH_AUDIT_OUT)")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    out_dir = a.out_dir or Path(os.environ.get(
        "BRANCH_AUDIT_OUT", str(DEFAULT_OUT))).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)

    repos = load_repos(a.repos_conf)
    if a.repo:
        wanted = set(a.repo)
        repos = [r for r in repos if r[0] in wanted]

    dispatch_dir = Path(os.environ.get(
        "DISPATCH_DIR", "~/.local/share/devin-dispatch")).expanduser()
    ids = active_task_ids()

    gv = sh(["git", "--version"], timeout=10).stdout.strip()
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "host": os.uname().nodename,
        "git_version": gv,
        "phase": "report-only",
        "repos": [],
        "summary": {"repos": 0, "refs": 0, "errors": 0,
                    "classes": {}},
    }

    try:
        max_runtime = (a.max_runtime if a.max_runtime is not None else
                       float(os.environ.get(
                           "BRANCH_AUDIT_MAX_RUNTIME", "1200")))
    except ValueError:
        max_runtime = 1200.0
    run_deadline = time.time() + max_runtime

    for name, path, dbranch in repos:
        if a.verbose:
            print(f"audit {name}: {path} (base origin/{dbranch})",
                  file=sys.stderr)
        if time.time() > run_deadline:
            res = {"name": name, "path": str(path),
                   "default_branch": dbranch, "branches": [],
                   "skipped": "run deadline exceeded"}
        else:
            try:
                res = audit_repo(name, path, dbranch, ids, dispatch_dir,
                                 a.local_only, a.no_fetch, a.upstream_scan,
                                 a.max_patch_commits, run_deadline)
            except Exception as e:  # never let one repo kill the audit
                res = {"name": name, "path": str(path),
                       "default_branch": dbranch, "branches": [],
                       "skipped": f"error: {e}"}
        if res.get("skipped"):
            if a.verbose:
                print(f"  skip: {res['skipped']}", file=sys.stderr)
        report["repos"].append(res)
        report["summary"]["repos"] += 0 if res.get("skipped") else 1
        for b in res["branches"]:
            report["summary"]["refs"] += 1
            cls = b.get("class", "error")
            report["summary"]["classes"][cls] = \
                report["summary"]["classes"].get(cls, 0) + 1
            if b.get("note", "").startswith("error") or \
                    b.get("merge_tree", "").startswith("error"):
                report["summary"]["errors"] += 1

    (out_dir / "latest.json").write_text(
        json.dumps(report, indent=2, sort_keys=False) + "\n")
    (out_dir / "latest.md").write_text(render_digest(report) + "\n")

    s = report["summary"]
    print(f"branch-audit: {s['refs']} refs across {s['repos']} repos — "
          + ", ".join(f"{k}={v}" for k, v in sorted(s["classes"].items()))
          + f"; wrote {out_dir}/latest.{{json,md}}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
