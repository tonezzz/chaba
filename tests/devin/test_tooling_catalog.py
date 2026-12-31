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
        self.assertEqual(len(tc.iter_tools(DOC)), 13)
        self.assertGreater(len(tc.iter_deploys(DOC)), 40)
        self.assertEqual(len(tc.iter_external(DOC)), 5)
        self.assertEqual(len(tc.iter_catalog_only(DOC)), 48)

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

    def test_pkg_content_heuristic(self):
        doc = {"package_managed": {"link_markers": [".local/share/uv"]}}
        out = tc.uncataloged(["tool-a", "tool-b"], doc,
                             is_pkg_content=lambda n: n == "tool-a")
        self.assertEqual(out, ["tool-b"])

    def test_catalog_only_names_subtracted_per_host(self):
        # OPS-3186: rendered/inline installs are cataloged by presence —
        # subtracted on declared hosts, still flagged elsewhere.
        entries = tc.iter_catalog_only(DOC)
        self.assertTrue(entries)
        jev = next(e for e in entries
                   if e["dest"] == "jevos-swap-reclaim.sh")
        self.assertEqual(jev["hosts"], ["idc03"])
        self.assertEqual(tc.uncataloged([jev["dest"]], DOC, host="idc03"),
                         [])
        # idc03-only entry: the same name on another host is still noise.
        self.assertEqual(tc.uncataloged([jev["dest"]], DOC,
                                        host="tony-dell"),
                         ["jevos-swap-reclaim.sh"])

    def test_rendered_names_no_longer_uncataloged(self):
        # The five OPS-3186 rendered/inline names from the classification
        # report's catalog_only bucket (+ git-cred-github-pat.sh) must be
        # subtracted on every host they were observed on.
        observed = {
            "ocb-converge.sh": ["con01", "tony-dell"],
            "fleet-converge.sh": ["idc02", "tony-dell"],
            "mcp-health-ssh.sh": ["idc02"],
            "chaba-session-capture": ["idc03", "tony-dell", "tony-omen"],
            "jevos-swap-reclaim.sh": ["idc03"],
            "git-cred-github-pat.sh": ["tony-omen"],
        }
        cat_dests = {e["dest"]: e["hosts"] for e in tc.iter_catalog_only(DOC)}
        for name, hosts in observed.items():
            self.assertIn(name, cat_dests, name)
            for host in hosts:
                self.assertIn(host, cat_dests[name], f"{name}@{host}")
                self.assertEqual(tc.uncataloged([name], DOC, host=host),
                                 [], f"{name} still UNCATALOGED on {host}")

    def test_catalog_gaps_2026_12_31_closed(self):
        # runner-tooling-catalog-gaps: every UNCATALOGED name from the
        # 2026-12-31 fleet audit must subtract on each host it was
        # observed on — repo-source names via deploys, host-local via
        # catalog_only.
        observed = {
            "caddy-inode-watch": ["idc02"],
            "dell-reboot-after-fleet.sh": ["tony-dell"],
            "deploy-ada.sh": ["idc03"],
            "disk-offload-wd750g.sh": ["tony-dell"],
            "embed-verify-gated-post.py": ["idc03"],
            "fleet-reboot.sh": ["tony-dell"],
            "gguf-add-pre.py": ["mn01"],
            "gmail-netdata-hygiene.py": ["idc03"],
            "mcp-debug": ["con01", "idc03", "tony-dell",
                          "tony-macbook", "tony-omen"],
            "os-update-run.sh": ["tony-dell"],
            "tony-dell-mcp-health.sh": ["tony-dell", "tony-omen"],
            "yt-dub-fixmap.th.json": ["tony-omen"],
            "yt-live.sh": ["tony-dell", "tony-omen"],
            "yt-vtt-dub.py": ["tony-dell"],
            "yt-whisper-vtt.py": ["tony-dell"],
        }
        for name, hosts in observed.items():
            for host in hosts:
                self.assertEqual(tc.uncataloged([name], DOC, host=host),
                                 [], f"{name} still UNCATALOGED on {host}")

    def test_dotfiles_and_empty_skipped(self):
        self.assertEqual(tc.uncataloged([".hidden", ""], DOC), [])


class ClassifyBinHead(unittest.TestCase):
    """Content-based package detection (OPS-3186) — the pure half of the
    remote audit's is_pkg_content; the playbook heredoc mirrors it."""

    MARKERS = tuple(tc.package_filters(DOC)["link_markers"])

    def test_elf_binary(self):
        self.assertEqual(tc.classify_bin_head(b"\x7fELF\x02\x01\x01\x00rest"),
                         "elf")

    def test_shebang_into_tool_dir(self):
        head = (b"#!/home/tony/.local/share/uv/tools/ruff/bin/python\n"
                b"import sys\n")
        self.assertEqual(tc.classify_bin_head(head, self.MARKERS),
                         "shebang-marker")
        head = b"#!/opt/node-v22.1.0-linux-x64/bin/node\n"
        self.assertEqual(tc.classify_bin_head(head, self.MARKERS),
                         "shebang-marker")

    def test_pip_entry_point_stub(self):
        head = (b"#!/usr/bin/python3\n"
                b"# -*- coding: utf-8 -*-\n"
                b"import re\n"
                b"import sys\n"
                b"from pytest import console_main\n"
                b"if __name__ == '__main__':\n"
                b"    sys.argv[0] = re.sub(r'(-script\\.pyw|\\.exe)?$', '',"
                b" sys.argv[0])\n"
                b"    sys.exit(console_main())\n")
        self.assertEqual(tc.classify_bin_head(head, self.MARKERS),
                         "pip-stub")

    def test_plain_scripts_not_package_managed(self):
        for head in (b"#!/bin/bash\necho hi\n",
                     b"#!/usr/bin/env python3\nprint('hi')\n",
                     b"#!/usr/bin/python3\nimport sys\nsys.exit(0)\n",
                     b"plain text, no shebang\n"):
            self.assertIsNone(tc.classify_bin_head(head, self.MARKERS), head)

    def test_empty_and_non_bytes_safe(self):
        self.assertIsNone(tc.classify_bin_head(b""))
        self.assertIsNone(tc.classify_bin_head(b"\x00\x01\x02\x03"))


class AuditContext(unittest.TestCase):
    def test_context_shape(self):
        ctx = tc.audit_context(REPO)
        self.assertEqual(ctx["schemaVersion"], 2)
        self.assertEqual(len(ctx["tools"]), 13)
        for t in ctx["tools"]:
            self.assertTrue(t["sha256"])
            self.assertIn(t["class"], ("required", "leaf"))
        self.assertTrue(all("want_sha256" in d for d in ctx["deploys"]))
        self.assertEqual(len(ctx["external"]), 5)
        self.assertEqual(len(ctx["catalog_only"]), 48)
        for e in ctx["catalog_only"]:
            self.assertTrue(e["dest"])
            self.assertTrue(e["hosts"])
        for section in ("names", "prefixes", "patterns", "link_markers"):
            self.assertIn(section, ctx["package"])

    def test_context_json_serializable(self):
        json.dumps(tc.audit_context(REPO))


if __name__ == "__main__":
    unittest.main()
