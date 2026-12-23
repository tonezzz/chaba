#!/usr/bin/env python3
"""check-ansible-jinja-literals.py — reject bash `${#...}` expansions in
jinja-templated surfaces (card ci-guard-reject-bash-array-length-expans).

Incident (timer-alert-idc02-ansible-repo-sync-tooling, 2026-12-23):
ansible/playbooks/repo-sync-recover.yml failed to parse for ~1 day after a
merge resurrected `${#DATA_PAT[@]}` — bash array-length expansion. Ansible
templates every task arg (shell/command/copy content/template results),
and jinja2 reads `{#` as a comment opener, so the task loader dies with
"failed at splitting arguments, either an unbalanced jinja2 block or
quotes" — taking down the whole playbook including the tooling_refresh
self-repair lane.

What is scanned (the jinja-exposed surface):
  - ansible/**/*.yml, ansible/**/*.yaml   (task args are templated)
  - ansible/**/*.j2                        (jinja templates)
  - scripts/**/*.j2                        (same, repo-side templates)
  - repo files referenced as `src:` of an ansible `template:` task
    (copy:/script: deploy VERBATIM — `${#arr[@]}` is legal bash there and
    is NOT flagged; only template:-rendered files pass through jinja2)

Escape hatch: a `${#` occurrence on a line that also carries the marker
`ansible-jinja-ok` is skipped (for the rare legitimate use).

Usage:
  python3 scripts/ops/check-ansible-jinja-literals.py            # whole repo
  python3 scripts/ops/check-ansible-jinja-literals.py --staged   # staged files
  python3 scripts/ops/check-ansible-jinja-literals.py FILE ...   # explicit

Exit 0 clean / 1 violations. Wired into .husky/pre-commit (staged mode) and
.github/workflows/ansible-lint.yml + repo-lint.yml (full scan).
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

BAD = "${#"
OK_MARKER = "ansible-jinja-ok"

# Extensions ansible jinja-templates wherever they live under ansible/.
GLOBS = ("ansible/**/*.yml", "ansible/**/*.yaml", "ansible/**/*.j2",
         "scripts/**/*.j2")

_SRC_RE = re.compile(r"""^\s*src:\s*['"]?([^'"\n#]+?)['"]?\s*(?:#.*)?$""")
_MODULE_RE = re.compile(r"^\s*(?:-\s+)?ansible(?:\.builtin)?\.([a-z_]+)\s*:")
_TEMPLATE_MODULES = {"template"}
# src: prefixes that anchor at a known dir; other {{ }} vars are skipped
# (their targets live under ansible/ and are already covered by GLOBS).
_ANCHORS = ("{{ playbook_dir }}", "{{ repo_root }}", "{{ controller_repo }}")


def _git_staged() -> list[str]:
    out = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"],
        cwd=ROOT, capture_output=True, text=True,
    )
    return out.stdout.splitlines() if out.returncode == 0 else []


def _resolve_src(raw: str, yml: Path) -> Path | None:
    """Resolve a template: src to a repo file, or None if not resolvable."""
    s = raw.strip().strip("'\"")
    anchor = ""
    for a in _ANCHORS:
        if s.startswith(a):
            anchor, s = a, s[len(a):].lstrip("/")
            break
    if "{{" in s or "{%" in s or "}}" in s:
        return None
    base = {"{{ playbook_dir }}": yml.parent,
            "{{ repo_root }}": ROOT,
            "{{ controller_repo }}": ROOT}.get(anchor, yml.parent)
    p = (base / s).resolve()
    try:
        return p if p.is_relative_to(ROOT.resolve()) else None
    except AttributeError:  # py<3.9
        return p if str(p).startswith(str(ROOT.resolve())) else None


def _template_srcs() -> set[str]:
    """Repo-relative paths rendered through ansible `template:` tasks."""
    found: set[str] = set()
    for yml in ROOT.glob("ansible/**/*.yml"):
        module = ""
        try:
            lines = yml.read_text(errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            m = _MODULE_RE.match(line)
            if m:
                module = m.group(1)
            s = _SRC_RE.match(line)
            if not s or module not in _TEMPLATE_MODULES:
                continue
            p = _resolve_src(s.group(1), yml)
            if p and p.is_file():
                try:
                    found.add(str(p.relative_to(ROOT.resolve())))
                except ValueError:
                    pass
    return found


def _in_scope(rel: str, templated: set[str]) -> bool:
    if rel in templated:
        return True
    if rel.startswith("ansible/") and rel.endswith((".yml", ".yaml", ".j2")):
        return True
    return rel.startswith("scripts/") and rel.endswith(".j2")


def find_hits(rel: str, lines: list[str]) -> list[tuple[str, int, str]]:
    """(rel, lineno, text) for each '${#' line lacking the ok-marker."""
    return [(rel, i, ln.strip()) for i, ln in enumerate(lines, 1)
            if BAD in ln and OK_MARKER not in ln]


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--staged"]
    staged = "--staged" in sys.argv[1:]

    templated = _template_srcs()

    if args:
        candidates = [ROOT / a for a in args]
    elif staged:
        candidates = [ROOT / f for f in _git_staged()]
    else:
        candidates = sorted({p for g in GLOBS for p in ROOT.glob(g)})
        candidates += [ROOT / rel for rel in sorted(templated)]

    hits: list[tuple[str, int, str]] = []
    for p in candidates:
        if not p.is_file():
            continue
        try:
            rel = str(p.resolve().relative_to(ROOT.resolve()))
        except ValueError:
            continue
        if not _in_scope(rel, templated):
            continue
        try:
            lines = p.read_text(errors="replace").splitlines()
        except OSError:
            continue
        hits.extend(find_hits(rel, lines))

    if not hits:
        return 0
    print("BLOCKED: bash '${#' array-length expansion inside a "
          "jinja-templated surface.", file=sys.stderr)
    print("   jinja2 reads '{#' as a comment opener — ansible's task loader "
          "dies with 'unbalanced jinja2 block or quotes' and the whole "
          "playbook cannot run (repo-sync-recover incident, 2026-12-23).",
          file=sys.stderr)
    for f, ln, text in hits:
        print(f"  {f}:{ln}: {text[:120]}", file=sys.stderr)
    print("   Fix: test emptiness with '[ -n \"${arr[*]:-}\" ]' / "
          "'${arr[*]+...}' or '-s file' checks instead of '${#arr[@]}'.",
          file=sys.stderr)
    print("   Legitimate rare use? Mark the line 'ansible-jinja-ok' or use "
          "git commit --no-verify.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
