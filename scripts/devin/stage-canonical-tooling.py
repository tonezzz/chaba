#!/usr/bin/env python3
"""stage-canonical-tooling — materialize runner-tooling manifest sources
at origin/master for ansible converge playbooks.

Why this exists (card runner-drift-sensor-mismatch-deploy-runn-cbb798):
the bootstrap audit (scripts/board/runner-fleet-health.py judge() and
scripts/devin/tooling_catalog.py _blob_sha256) judges every pinned tool
and deploys-registry entry against origin/master — never against the
controller's possibly-stale or diverged working tree. The converge
playbooks used to copy <worktree>/<source>, so a stale controller
checkout made --check measure the wrong bytes: installed==stale-worktree
read changed=0 while the audit kept flagging installed!=pin, and an
apply would have installed the stale bytes and gone silently clean.

This script stages the manifest plus the wanted source files from
`git show origin/master:<path>` into a stage dir on the controller,
falling back to working-tree bytes per file only when the path does not
exist at origin/master (branch-local additions, scratch checkouts,
missing origin). Playbooks then copy from the stage dir, so --check
measures installed-vs-canonical and apply deploys canonical bytes —
the same reference the audit pins against.

Usage (controller-side, via ansible lookup('pipe') or directly):

  python3 scripts/devin/stage-canonical-tooling.py \
      --repo /path/to/chaba --kind tools [--stage-dir DIR]

  --kind tools    manifest.tools[].source          (deploy-runner-tools)
  --kind deploys  deploys[] repo-canonical subset  (local-bin-repo-converge)

Prints one JSON document on stdout:
  {ok, kind, canonical, source_root, manifest, staged, fallback,
   missing, origin_master}

`canonical` is true when the manifest itself came from origin/master.
`fallback` lists paths served from the working tree (not on
origin/master); `missing` lists wanted paths absent from both — the
playbook's copy task will fail loudly on those, which is correct (a
manifest referencing a nonexistent source is itself drift).

The stage dir is content-stable per (kind, manifest blob): a marker file
records the staged manifest sha so repeat lookups (ansible templates
vars per host) skip re-staging and just re-emit the JSON.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MANIFEST_REL = "scripts/devin/runner-tooling.manifest.json"
# Same filter local-bin-repo-converge.yml applies per host, minus the
# hosts[] scoping — staging is a controller-side superset; each target
# host still picks its own subset from the manifest at copy time.
DEPLOYS_DEPLOY_RE = ("local-bin-repo-converge", "manual")
DEPLOYS_SOURCE_PREFIXES = ("scripts/", "stacks/")


def _git(repo: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True, timeout=timeout)
    except Exception as e:  # noqa: BLE001 — report, don't crash the lookup
        return subprocess.CompletedProcess(args, 127, b"", str(e).encode())


def _git_show(repo: Path, rel: str) -> bytes | None:
    r = _git(repo, "show", f"origin/master:{rel}")
    return r.stdout if r.returncode == 0 else None


def _worktree_bytes(repo: Path, rel: str) -> bytes | None:
    try:
        p = repo / rel
        return p.read_bytes() if p.is_file() else None
    except Exception:
        return None


def _canonical_bytes(repo: Path, rel: str) -> tuple[bytes | None, bool]:
    """-> (bytes, from_origin_master)."""
    b = _git_show(repo, rel)
    if b is not None:
        return b, True
    b = _worktree_bytes(repo, rel)
    return (b, False) if b is not None else (None, False)


def _load_manifest(doc: bytes | None, repo: Path) -> tuple[dict | None, bool]:
    """-> (manifest dict, canonical?)."""
    if doc is not None:
        try:
            return json.loads(doc), True
        except Exception:
            pass
    p = repo / MANIFEST_REL
    try:
        return json.loads(p.read_text()), False
    except Exception:
        return None, False


def wanted_sources(manifest: dict, kind: str) -> list[str]:
    if kind == "tools":
        return sorted({
            str(v.get("source"))
            for v in (manifest.get("tools") or {}).values()
            if isinstance(v, dict) and v.get("source")})
    if kind == "deploys":
        out = set()
        for v in (manifest.get("deploys") or {}).values():
            if not isinstance(v, dict):
                continue
            src = str(v.get("source") or "")
            dep = str(v.get("deploy") or "")
            if src.startswith(DEPLOYS_SOURCE_PREFIXES) and \
                    any(tok in dep for tok in DEPLOYS_DEPLOY_RE):
                out.add(src)
        return sorted(out)
    if kind == "pins":
        # fleet-repo-sync checkout-sha sensor: tools sources only.
        return wanted_sources(manifest, "tools")
    raise SystemExit(f"unknown --kind {kind!r} (tools|deploys|pins)")


def default_stage_dir(kind: str) -> Path:
    base = Path.home() / ".cache" / "chaba-canonical-tooling"
    return base / kind


def stage(repo: Path, kind: str, stage_dir: Path) -> dict:
    mbytes = _git_show(repo, MANIFEST_REL)
    manifest, m_canonical = _load_manifest(mbytes, repo)
    if manifest is None:
        return {"ok": False, "kind": kind,
                "error": f"manifest unreadable at origin/master or "
                         f"{MANIFEST_REL} in worktree",
                "source_root": str(repo), "manifest": {},
                "staged": 0, "fallback": [], "missing": []}

    sources = wanted_sources(manifest, kind)
    # The manifest itself rides along so playbooks can re-derive lists.
    paths = [MANIFEST_REL] + sources

    # Freshness marker: identical manifest blob -> prior stage is valid.
    marker = stage_dir / ".manifest-sha256"
    msha = hashlib.sha256(
        json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    if marker.is_file() and marker.read_text().strip() == msha \
            and (stage_dir / MANIFEST_REL).is_file():
        staged = {"ok": True, "kind": kind, "canonical": m_canonical,
                  "source_root": str(stage_dir), "manifest": manifest,
                  "staged": len(sources), "fallback": [], "missing": [],
                  "cached": True}
        return staged

    stage_dir.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="cts-", dir=stage_dir.parent))
    fallback, missing = [], []
    try:
        for rel in paths:
            data, from_git = _canonical_bytes(repo, rel)
            if data is None:
                missing.append(rel)
                continue
            if not from_git:
                fallback.append(rel)
            dest = tmp / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        if missing:
            # A wanted source absent from BOTH origin/master and the
            # worktree is real drift — still emit the stage (partial)
            # and let the playbook's copy task fail on the missing file.
            pass
        # Atomic-ish swap: stage_dir is per-kind, single writer per
        # lookup; rename keeps concurrent readers off a half-written dir.
        old = stage_dir.with_name(stage_dir.name + ".old")
        if old.exists():
            shutil.rmtree(old, ignore_errors=True)
        if stage_dir.exists():
            stage_dir.rename(old)
        tmp.rename(stage_dir)
        shutil.rmtree(old, ignore_errors=True)
        (stage_dir / ".manifest-sha256").write_text(msha + "\n")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    return {"ok": True, "kind": kind, "canonical": m_canonical,
            "source_root": str(stage_dir), "manifest": manifest,
            "staged": len(sources) - len(missing),
            "fallback": fallback, "missing": missing}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True, type=Path,
                    help="chaba checkout root (controller side)")
    ap.add_argument("--kind", required=True,
                    choices=["tools", "deploys", "pins"])
    ap.add_argument("--stage-dir", type=Path, default=None,
                    help="stage dir (default ~/.cache/chaba-canonical-tooling/<kind>)")
    args = ap.parse_args()

    repo = args.repo.resolve()
    stage_dir = (args.stage_dir or default_stage_dir(args.kind)).resolve()
    out = stage(repo, args.kind, stage_dir)
    out["repo"] = str(repo)
    # Controller-side origin/master sha — fleet-repo-sync's staleness
    # detector compares each host's last-fetched ref against this.
    sha = _git(repo, "rev-parse", "origin/master")
    out["origin_master"] = (
        sha.stdout.decode().strip() if sha.returncode == 0 else "")
    print(json.dumps(out, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
