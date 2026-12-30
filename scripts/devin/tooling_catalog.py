#!/usr/bin/env python3
"""Fleet tooling catalog — shared reader for runner-tooling.manifest.json.

schemaVersion 2 (card fleet-tooling-catalog-v2, OPS-3151) makes
scripts/devin/runner-tooling.manifest.json the SINGLE catalog for managed
~/.local/bin tools. It carries three sections:

  tools      — content-pinned runner tools (the original v1 set). Each
               entry keeps source/dest/sha256 and gains class, delivery,
               scope, update_policy. These are the tools
               sync-runner-tools.sh installs and deploy-runner-tools.yml
               converges.
  deploys    — repo->~/.local/bin deploys outside the pin set, migrated
               verbatim from the retired local-bin-deploys.manifest.json.
               No sha256 pin: expected content is sha256(repo source),
               computed live — the same semantics runner-fleet-health.py
               used. class/delivery are normalized additions.
  external   — pointers (NOT copies) into
               docs/ssot/infrastructure/ssot.software-versions.yml for the
               five versioned tools whose probe/policy lives there.
  catalog_only — rendered/inline/host-local installs with no single
               byte-checkable repo source (OPS-3186): ansible template
               renders, copy content:-inline blocks, archived one-off
               playbooks, deliberate host-local files. Presence is
               cataloged per declared hosts; the uncataloged audit
               subtracts dest WITHOUT any hash check.

package_managed declares names/prefixes/globs/link-target markers that
the uncataloged-binary audit subtracts from ~/.local/bin listings so
pip/npm/pipx/ansible-installed console scripts don't drown the signal.
classify_bin_head() adds the content-based half of that detection —
ELF binaries, shebang-into-tool-dir scripts, and pip entry-point stubs
are recognized by file shape so package_managed.names doesn't have to
list every installed tool (OPS-3186).

Consumers:
  ansible/playbooks/audit-runner-tools.yml — `lookup('pipe', ... --audit-context)`
  tests/devin/test_tooling_catalog.py
  scripts/board/runner-fleet-health.py has its own remote probe (git-blob
  reads on the host) — it does not import this file.

stdlib only — controller-side and test-side use; remote hosts never run it.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import sys
from pathlib import Path

MANIFEST_REL = "scripts/devin/runner-tooling.manifest.json"
LEGACY_DEPLOYS_REL = "scripts/devin/local-bin-deploys.manifest.json"
SOFTWARE_VERSIONS = "docs/ssot/infrastructure/ssot.software-versions.yml"

CLASSES = ("required", "leaf", "catalog-only")
DELIVERIES = ("ansible", "repo-sync", "self-update", "manual")


def load_manifest(path) -> dict:
    """Parse a manifest file (v1 or v2). Returns {} on any failure."""
    try:
        doc = json.loads(Path(path).read_text())
    except Exception:
        return {}
    return doc if isinstance(doc, dict) else {}


def schema_version(doc: dict) -> int:
    try:
        return int(doc.get("schemaVersion") or 1)
    except (TypeError, ValueError):
        return 1


def _as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    return [str(value)]


def _delivery_from_deploy_string(deploy: str) -> list:
    """Normalize a v1 deploys[].deploy prose string to delivery enums.

    'ansible:tony-macbook-base.yml (macbook); manual on tony-omen' ->
    ['ansible', 'manual']. Anything unrecognized degrades to ['manual']
    only when the string says manual, else ['ansible'] when it says
    ansible — never invent a delivery the text doesn't claim.
    """
    text = (deploy or "").lower()
    out = []
    if "ansible:" in text or text.startswith("ansible"):
        out.append("ansible")
    if "manual" in text:
        out.append("manual")
    if "repo-sync" in text or "sync-runner-tools" in text:
        out.append("repo-sync")
    if "self-update" in text or "self update" in text:
        out.append("self-update")
    return out or ["manual"]


def _entry_class(required: bool) -> str:
    return "required" if required else "leaf"


def iter_tools(doc: dict) -> list:
    """Normalized pinned-tool entries (v1 and v2 shapes)."""
    out = []
    for key, val in (doc.get("tools") or {}).items():
        if not isinstance(val, dict):
            continue
        out.append({
            "key": key,
            "kind": "tool",
            "source": val.get("source") or "",
            "dest": val.get("dest") or "",
            "sha256": val.get("sha256") or "",
            "class": val.get("class") or "required",
            "delivery": _as_list(val.get("delivery")) or ["repo-sync"],
            "scope": val.get("scope") or "runner-fleet",
            "update_policy": val.get("update_policy") or "content-pin",
            "note": val.get("note") or "",
        })
    return out


def _file_sha256(path: Path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except Exception:
        return None


def _blob_sha256(repo_root: Path, rel: str):
    """sha256 of a repo file at origin/master — the canonical reference
    runner-fleet-health.py judges against. Falls back to working-tree
    bytes when git/origin is unavailable (scratch checkouts, tests)."""
    try:
        import subprocess
        r = subprocess.run(
            ["git", "-C", str(repo_root), "show",
             f"origin/master:{rel}"],
            capture_output=True, timeout=30)
        if r.returncode == 0:
            return hashlib.sha256(r.stdout).hexdigest()
    except Exception:
        pass
    return _file_sha256(repo_root / rel)


def iter_deploys(doc: dict, repo_root=None) -> list:
    """Normalized deploy entries. repo_root enables want-sha computation."""
    out = []
    for key, val in (doc.get("deploys") or {}).items():
        if not isinstance(val, dict):
            continue
        src = val.get("source") or ""
        want = _blob_sha256(Path(repo_root), src) \
            if repo_root and src else None
        out.append({
            "key": key,
            "kind": "deploy",
            "source": src,
            "dest": val.get("dest") or "",
            "hosts": _as_list(val.get("hosts")),
            "required": bool(val.get("required")),
            "class": val.get("class") or _entry_class(bool(val.get("required"))),
            "delivery": (_as_list(val.get("delivery"))
                         or _delivery_from_deploy_string(val.get("deploy") or "")),
            "deploy": val.get("deploy") or "",
            "want_sha256": want,
        })
    return out


def iter_external(doc: dict) -> list:
    """Catalog-only references into ssot.software-versions.yml."""
    out = []
    for key, val in (doc.get("external") or {}).items():
        if not isinstance(val, dict):
            continue
        out.append({
            "key": key,
            "kind": "external",
            "catalog": val.get("catalog") or SOFTWARE_VERSIONS,
            "section": val.get("section") or f"tools.{key}",
            "bins": _as_list(val.get("bins")),
            "note": val.get("note") or "",
        })
    return out


def iter_catalog_only(doc: dict) -> list:
    """Catalog-only entries: presence cataloged, bytes never checked.

    For installs no deploys entry can express — per-host template
    renders, copy content:-inline bodies, archived one-off playbooks,
    deliberate host-local files (OPS-3186, report bucket catalog_only).
    """
    out = []
    for key, val in (doc.get("catalog_only") or {}).items():
        if not isinstance(val, dict):
            continue
        out.append({
            "key": key,
            "kind": "catalog-only",
            "dest": val.get("dest") or "",
            "hosts": _as_list(val.get("hosts")),
            "source": val.get("source") or "",
            "delivery": _as_list(val.get("delivery")) or ["manual"],
            "class": "catalog-only",
            "note": val.get("note") or "",
        })
    return out


def package_filters(doc: dict) -> dict:
    """Package-manager exclusion sets for the uncataloged audit."""
    pkg = doc.get("package_managed") or {}
    return {
        "names": set(_as_list(pkg.get("names"))),
        "prefixes": [str(p) for p in _as_list(pkg.get("prefixes"))],
        "patterns": [str(p) for p in _as_list(pkg.get("patterns"))],
        "link_markers": [str(m) for m in _as_list(pkg.get("link_markers"))],
    }


def known_bins(doc: dict, host: str | None = None) -> set:
    """Every ~/.local/bin name the catalog accounts for.

    host filters deploys entries to those declaring the host; tools and
    external bins are fleet-wide. Pass host=None to subtract everything
    (conservative — used when the remote can't name itself).
    """
    names = set()
    for t in iter_tools(doc):
        if t["dest"]:
            names.add(t["dest"])
    for d in iter_deploys(doc):
        if d["dest"] and (host is None or host in d["hosts"]):
            names.add(d["dest"])
    for e in iter_external(doc):
        names.update(e["bins"])
    for e in iter_catalog_only(doc):
        if e["dest"] and (host is None or host in e["hosts"]):
            names.add(e["dest"])
    return names


ELF_MAGIC = b"\x7fELF"
BIN_HEAD_BYTES = 8192


def classify_bin_head(head: bytes, link_markers=()) -> str | None:
    """Content-based package-managed verdict for one ~/.local/bin file.

    `head` is the first bytes of the file (BIN_HEAD_BYTES is enough).
    Returns 'elf' | 'shebang-marker' | 'pip-stub' | None:

      elf            — ELF magic: a compiled tool binary (restic, uv,
                       node, ollama, ...). Not a script the catalog can
                       meaningfully byte-compare anyway.
      shebang-marker — #! line whose interpreter path contains a
                       package_managed.link_markers entry (tool-dir
                       venvs: uv tools/python, esphome, hermes, node).
      pip-stub       — pip/distlib console-script shape: shebang +
                       `import re` + `import sys` + `re.sub(` +
                       `sys.exit(` loader (pip --user / pipx-style
                       entry points installed as real files).

    Pure: callers supply bytes. The remote audit block in
    ansible/playbooks/audit-runner-tools.yml mirrors this logic inline
    (it cannot import this file) — keep the two in sync.
    """
    if not head:
        return None
    if head[:4] == ELF_MAGIC:
        return "elf"
    if not head.startswith(b"#!"):
        return None
    shebang = head.split(b"\n", 1)[0].decode("utf-8", "replace")
    if any(m in shebang for m in link_markers):
        return "shebang-marker"
    lines = [ln.strip() for ln in
             head[:BIN_HEAD_BYTES].decode("utf-8", "replace").splitlines()[:60]]
    if (any(ln == "import re" for ln in lines)
            and any(ln == "import sys" for ln in lines)
            and any("re.sub(" in ln for ln in lines)
            and any(ln.startswith("sys.exit(") for ln in lines)):
        return "pip-stub"
    return None


def _is_package_managed(name: str, pkg: dict, is_pkg_link=None,
                        is_pkg_content=None) -> bool:
    if name in pkg["names"]:
        return True
    if any(name.startswith(p) for p in pkg["prefixes"]):
        return True
    if any(fnmatch.fnmatch(name, p) for p in pkg["patterns"]):
        return True
    if is_pkg_link is not None and is_pkg_link(name):
        return True
    if is_pkg_content is not None and is_pkg_content(name):
        return True
    return False


def uncataloged(names, doc: dict, host: str | None = None,
                is_pkg_link=None, is_pkg_content=None) -> list:
    """~/.local/bin names the catalog does not account for, sorted.

    Pure: `names` is an iterable of basenames. `is_pkg_link(name)` and
    `is_pkg_content(name)` are optional callables for the symlink-into-
    package-dir and file-content heuristics (the remote audit supplies
    both, backed by os.path.realpath and a head-bytes read).
    """
    known = known_bins(doc, host=host)
    pkg = package_filters(doc)
    out = []
    for raw in names:
        name = str(raw)
        if not name or name.startswith("."):
            continue
        if name in known:
            continue
        if _is_package_managed(name, pkg, is_pkg_link, is_pkg_content):
            continue
        out.append(name)
    return sorted(set(out))


def _audit_ctx(doc: dict, repo_root) -> dict:
    tools = [{k: t[k] for k in ("key", "dest", "sha256", "class",
                              "delivery", "scope")}
             for t in iter_tools(doc)]
    deploys = [{k: d[k] for k in ("key", "dest", "source", "hosts",
                                "required", "class", "delivery",
                                "want_sha256")}
               for d in iter_deploys(doc, repo_root=repo_root)]
    external = [{"key": e["key"], "bins": e["bins"],
                 "catalog": e["catalog"]} for e in iter_external(doc)]
    catalog_only = [{"key": e["key"], "dest": e["dest"],
                     "hosts": e["hosts"], "source": e["source"],
                     "delivery": e["delivery"]}
                    for e in iter_catalog_only(doc)]
    return {
        "schemaVersion": schema_version(doc),
        "tools": tools,
        "deploys": deploys,
        "external": external,
        "catalog_only": catalog_only,
        "package": {k: sorted(v) if isinstance(v, set) else v
                    for k, v in package_filters(doc).items()},
    }


def audit_context(repo_root) -> dict:
    """The JSON document audit-runner-tools.yml feeds to remote hosts.

    One lookup('pipe') call on the controller produces everything the
    per-host python needs: pinned tools (want=pin), deploys (want=sha256
    of the controller's repo source — the same bytes deploy playbooks
    would copy), external bin names, catalog-only presence entries
    (rendered/inline installs — subtracted from UNCATALOGED, never
    byte-checked), and the package-managed filters.
    """
    repo = Path(repo_root)
    return _audit_ctx(load_manifest(repo / MANIFEST_REL), repo)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", default=None,
                    help="repo root (default: two levels above this file)")
    ap.add_argument("--audit-context", action="store_true",
                    help="emit the audit-runner-tools.yml context JSON")
    ap.add_argument("--manifest", default=None,
                    help="override manifest path (tests)")
    args = ap.parse_args()
    repo = Path(args.repo) if args.repo else \
        Path(__file__).resolve().parents[2]
    manifest = Path(args.manifest) if args.manifest else \
        repo / MANIFEST_REL
    if args.audit_context:
        doc = load_manifest(manifest)
        # audit_context re-loads from the canonical path; for --manifest
        # overrides build the same shape from the loaded doc.
        ctx = _audit_ctx(doc, repo)
        json.dump(ctx, sys.stdout)
        sys.stdout.write("\n")
        return 0
    doc = load_manifest(manifest)
    print(json.dumps({
        "schemaVersion": schema_version(doc),
        "tools": len(iter_tools(doc)),
        "deploys": len(iter_deploys(doc)),
        "external": len(iter_external(doc)),
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
