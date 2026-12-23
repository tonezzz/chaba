"""check-ansible-jinja-literals coverage (card
ci-guard-reject-bash-array-length-expans-3ee253).

Pins the jinja2 `{#` comment-opener trap: bash `${#arr[@]}` inside
ansible-templated surfaces must be rejected; verbatim-deployed
scripts/*.sh are exempt (copy:/script: never jinja-render the file).
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "check-ansible-jinja-literals.py"

spec = importlib.util.spec_from_file_location(
    "check_ansible_jinja_literals", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class FindHitsTests(unittest.TestCase):
    def test_flags_bash_array_length(self):
        hits = mod.find_hits("ansible/playbooks/x.yml",
                             ['if [ "${#arr[@]}" -gt 0 ]; then'])
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][1], 1)

    def test_ignores_star_expansion_and_marker(self):
        lines = [
            'if [ -n "${arr[*]:-}" ]; then',
            'echo "${#n[@]}"  # ansible-jinja-ok',
            'plain text',
        ]
        self.assertEqual(mod.find_hits("f", lines), [])


class ScopeTests(unittest.TestCase):
    def test_playbook_and_j2_in_scope(self):
        for rel in ("ansible/playbooks/x.yml", "ansible/templates/x.j2",
                    "scripts/foo.j2"):
            self.assertTrue(mod._in_scope(rel, set()), rel)

    def test_verbatim_sh_exempt_unless_template_rendered(self):
        self.assertFalse(mod._in_scope("scripts/foo.sh", set()))
        self.assertTrue(mod._in_scope("scripts/foo.sh", {"scripts/foo.sh"}))


class ResolveSrcTests(unittest.TestCase):
    def test_playbook_dir_relative(self):
        yml = REPO / "ansible" / "playbooks" / "x.yml"
        p = mod._resolve_src("{{ playbook_dir }}/../templates/x.j2", yml)
        self.assertIsNotNone(p)
        self.assertTrue(str(p).endswith("ansible/templates/x.j2"))

    def test_repo_root_anchor(self):
        yml = REPO / "ansible" / "playbooks" / "x.yml"
        p = mod._resolve_src("{{ repo_root }}/scripts/ops/x.sh", yml)
        self.assertIsNotNone(p)
        self.assertTrue(str(p).endswith("scripts/ops/x.sh"))

    def test_unresolvable_var_skipped(self):
        yml = REPO / "ansible" / "playbooks" / "x.yml"
        self.assertIsNone(
            mod._resolve_src("{{ some_var }}/x.sh", yml))


class RepoCleanTests(unittest.TestCase):
    """The shipped tree must pass its own gate (the incident files)."""

    def test_full_scan_clean(self):
        import subprocess
        out = subprocess.run(
            ["python3", str(SCRIPT)], cwd=REPO,
            capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)


if __name__ == "__main__":
    unittest.main()
