"""Tests for scripts/devin/tooling_catalog.py — the v2 catalog reader.

Card fleet-tooling-catalog-v2 (OPS-3151): the manifest is the single
catalog for managed ~/.local/bin tools. These tests pin the normalizer
(v1/v2 shapes), the uncataloged-binary classifier, and the audit-context
export that audit-runner-tools.yml consumes via lookup('pipe').
"""
from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CATALOG_PY = REPO / "scripts" / "devin" / "tooling_catalog.py"
MANIFEST = REPO / "scripts" / "devin" / "runner-tooling.manifest.json"

spec = importlib.util.spec_from_file_location("tooling_catalog",
                                              CATALOG_PY)
tc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tc)

DOC = json.loads(MANIFEST.read_text())


class LoadAndIterate(unittest.TestCase):
    def test_real_manifest_loads_as_v2(self):
        self.assertEqual(tc.schema_version(DOC), 2)
        self.assertEqual(len(tc.iter_tools(DOC)), 10)
        self.assertGreater(len(tc.iter_deploys(DOC)), 40)
        self.assertEqual(len(tc.iter_external(DOC)), 5)

    def test_v1_manifest_still_reads(self):
        v1 = {"schemaVersion": 1,
              "tools": {"t": {"source": "s", "dest": "d",
                              "sha256": "0" * 64}}}
        self.assertEqual(tc.schema_version(v1), 1)
        tools = tc.iter_tools(v1)
        self.assertEqual(tools[0]["dest"], "d")
        self.assertEqual(tools[0]["class"], "required")  # v1 default
        self.assertEqual(tc.iter_deploys(v1), [])

    def test_tool_entry_fields(self):
        tools = {t["key"]: t for t in tc.iter_tools(DOC)}
        self.assertEqual(tools["runner_agent"]["class"], "required")
        self.assertIn("self-update", tools["runner_agent"]["delivery"])
        self.assertEqual(tools["dispatch_queue"]["class"], "leaf")

    def test_deploy_delivery_normalization(self):
        doc = {"deploys": {
            "a": {"dest": "a", "source": "s", "hosts": ["h"],
                  "required": True,
                  "deploy": "ansible:x.yml"},
            "b": {"dest": "b", "source": "s", "hosts": ["h"],
                  "required": False,
                  "deploy": "manual (repo-canonical)"},
            "c": {"dest": "c", "source": "s", "hosts": ["h"],
                  "required": True,
                  "deploy": "ansible:m.yml (mac); manual on dell"},
        }}
        deps = {d["key"]: d for d in tc.iter_deploys(doc)}
        self.assertEqual(deps["a"]["delivery"], ["ansible"])
        self.assertEqual(deps["b"]["delivery"], ["manual"])
        self.assertEqual(deps["c"]["delivery"], ["ansible", "manual"])
        self.assertEqual(deps["a"]["class"], "required")
        self.assertEqual(deps["b"]["class"], "leaf")

    def test_deploy_want_sha_computed_from_repo(self):
        deps = tc.iter_deploys(DOC, repo_root=REPO)
        withwant = [d for d in deps if d["want_sha256"]]
        self.assertGreater(len(withwant), 40)
        for d in withwant:
            self.assertEqual(len(d["want_sha256"]), 64)


class UncatalogedClassifier(unittest.TestCase):
    def test_cataloged_names_subtracted(self):
        names = [t["dest"] for t in tc.iter_tools(DOC)]
        names += [d["dest"] for d in tc.iter_deploys(DOC)
                  if "mn01" in d["hosts"]]
        self.assertEqual(tc.uncataloged(names, DOC, host="mn01"), [])

    def test_unknown_binary_is_flagged(self):
        out = tc.uncataloged(["totally-unknown-tool"], DOC, host="mn01")
        self.assertEqual(out, ["totally-unknown-tool"])

    def test_package_managed_names_and_patterns(self):
        for n in ("uv", "yt-dlp", "ansible-playbook", "foo.old",
                  "x.pre-ansible-20261125", "runner-agent.py~"):
            self.assertEqual(tc.uncataloged([n], DOC, host="mn01"), [], n)

    def test_deploy_host_scoping(self):
        # A dest declared only for tony-omen is NOT subtracted on mn01.
        omen_only = [d["dest"] for d in tc.iter_deploys(DOC)
                     if d["hosts"] == ["tony-omen"]]
        self.assertTrue(omen_only)
        host = "mn01"
        flagged = tc.uncataloged(omen_only[:1], DOC, host=host)
        self.assertEqual(flagged, omen_only[:1])
        # ...but it IS subtracted on its declared host.
        self.assertEqual(tc.uncataloged(omen_only[:1], DOC,
                                        host="tony-omen"), [])

    def test_pkg_link_heuristic(self):
        doc = {"package_managed": {"link_markers": ["lib/node_modules"]}}
        out = tc.uncataloged(["shim"], doc,
                             is_pkg_link=lambda n: n == "shim")
        self.assertEqual(out, [])

    def test_dotfiles_and_empty_skipped(self):
        self.assertEqual(tc.uncataloged([".hidden", ""], DOC), [])


class AuditContext(unittest.TestCase):
    def test_context_shape(self):
        ctx = tc.audit_context(REPO)
        self.assertEqual(ctx["schemaVersion"], 2)
        self.assertEqual(len(ctx["tools"]), 10)
        for t in ctx["tools"]:
            self.assertTrue(t["sha256"])
            self.assertIn(t["class"], ("required", "leaf"))
        self.assertTrue(all("want_sha256" in d for d in ctx["deploys"]))
        self.assertEqual(len(ctx["external"]), 5)
        for section in ("names", "prefixes", "patterns", "link_markers"):
            self.assertIn(section, ctx["package"])

    def test_context_json_serializable(self):
        json.dumps(tc.audit_context(REPO))


if __name__ == "__main__":
    unittest.main()
