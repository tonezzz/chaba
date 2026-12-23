"""Contract + judge tests for the deploys section of the v2 tooling catalog.

Card local-bin-drift-check-beyond-runner-agent (OPS-2047): the manifest
is the registry of repo->~/.local/bin deploys OUTSIDE the runner-tooling
pin set. Catalog v2 (OPS-3151) folded it into the `deploys` section of
scripts/devin/runner-tooling.manifest.json — the retired sibling file
local-bin-deploys.manifest.json must stay gone. runner-fleet-health.py's
probe reads deploys from origin/master on each host (v1 fallback to the
sibling file during migration), hashes the installed dest, and judge()
turns a mismatch into a local-bin violation — the same channel
runner-agent drift uses.

These tests pin the contract so a malformed entry can't silently go
unjudged: every declared source must exist in the repo, every (host,
dest) pair must be unique, declared hosts must be real fleet members,
and the registry must stay disjoint from the pinned tools section
(which has its own pin-based check).
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MANIFEST = REPO / "scripts" / "devin" / "runner-tooling.manifest.json"
LEGACY = REPO / "scripts" / "devin" / "local-bin-deploys.manifest.json"
TOOLING = MANIFEST
sys.path.insert(0, str(REPO / "scripts" / "board"))
os.environ.setdefault("CHABA_REPO", str(REPO))


def _load(filename: str, module: str):
    spec = importlib.util.spec_from_file_location(
        module, REPO / "scripts" / "board" / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fh = _load("runner-fleet-health.py", "runner_fleet_health")


def deploys() -> dict:
    return json.loads(MANIFEST.read_text()).get("deploys") or {}


def probe_with(local_bin: dict) -> dict:
    """Minimal healthy probe + an injected local_bin section."""
    return {
        "git_ok": True,
        "runner_env": {"RUNNER_LABELS": "push:chaba"},
        "repos": {"chaba": {
            "exists": True, "has_git": True, "behind": 0,
            "remote": "git@github.com:tonezzz/chaba.git",
            "fetch_ok": True, "push_probe": True}},
        "installed": {},
        "tool_pins": {"ok": True, "tools": {}},
        "local_bin": local_bin,
        "dispatch_repos": {"resolved_dir": "/tmp/x", "import_ok": True,
                           "missing": []},
        "devin": {"path": "/usr/local/bin/devin"},
    }


def local_bin(entries: dict, ok: bool = True) -> dict:
    return {"ok": ok, "err": "" if ok else "boom", "entries": entries}


def entry(dest="x.sh", source="scripts/devin/x.sh", hosts=("tony-dell",),
          required=True, want="aaaa", got="aaaa", exists=True,
          deploy="manual") -> dict:
    return {"dest": dest, "source": source, "hosts": list(hosts),
            "required": required, "deploy": deploy, "want": want,
            "got": got, "exists": exists}


class ManifestContract(unittest.TestCase):
    def test_legacy_sibling_manifest_is_gone(self):
        # Single-catalog rule (OPS-3151): the deploys registry lives in
        # runner-tooling.manifest.json only.
        self.assertFalse(LEGACY.exists(),
                         f"{LEGACY.name} must stay deleted — deploys "
                         f"belong in the v2 catalog")

    def test_catalog_is_schema_v2(self):
        doc = json.loads(MANIFEST.read_text())
        self.assertEqual(doc.get("schemaVersion"), 2)
        for section in ("tools", "deploys", "external",
                        "package_managed"):
            self.assertIn(section, doc)

    def test_deploy_entries_carry_v2_fields(self):
        for key, e in deploys().items():
            with self.subTest(entry=key):
                self.assertIn(e.get("class"), ("required", "leaf",
                                               "catalog-only"))
                self.assertIsInstance(e.get("delivery"), list)
                self.assertTrue(e["delivery"], f"{key}: empty delivery")

    def test_every_entry_is_well_formed(self):
        deps = deploys()
        self.assertGreater(len(deps), 40,
                           "registry looks truncated — the census "
                           "enumerated ~60 deploys")
        for key, e in deps.items():
            with self.subTest(entry=key):
                for field in ("dest", "source", "hosts", "deploy"):
                    self.assertTrue(e.get(field),
                                    f"{key}: missing/empty {field}")
                self.assertIsInstance(e["hosts"], list)
                self.assertTrue(e["hosts"], f"{key}: empty hosts")
                self.assertTrue(e["source"].startswith(("scripts/",
                                                       "ansible/",
                                                       "stacks/")),
                                f"{key}: source outside repo trees")
                self.assertNotIn("..", e["source"])
                self.assertTrue((REPO / e["source"]).is_file(),
                                f"{key}: source missing {e['source']}")

    def test_host_dest_pairs_unique(self):
        seen = {}
        for key, e in deploys().items():
            for host in e["hosts"]:
                pair = (host, e["dest"])
                self.assertNotIn(pair, seen,
                                 f"{host}:~/.local/bin/{e['dest']} "
                                 f"declared twice ({seen.get(pair)} + {key})")
                seen[pair] = key

    def test_declared_hosts_are_fleet_members(self):
        fleet = set(fh.fleet())
        for key, e in deploys().items():
            for host in e["hosts"]:
                self.assertIn(host, fleet,
                              f"{key}: host {host} not in runner_fleet")

    def test_disjoint_from_runner_tooling_pins(self):
        # Pinned tools are already covered by the tool-pin check; an
        # entry here would double-report (or worse, fight the pin).
        tooling_dests = {v.get("dest") for v in
                         json.loads(TOOLING.read_text())
                         .get("tools", {}).values()}
        for key, e in deploys().items():
            self.assertNotIn(e["dest"], tooling_dests,
                             f"{key}: dest {e['dest']} is a pinned tool")

    def test_desktop_standard_is_ansible_canonical(self):
        # The card's headline fix: desktop-standard.sh must have exactly
        # one canonical deploy path (ansible), not manual copies.
        e = deploys().get("desktop_standard")
        self.assertIsNotNone(e, "desktop_standard entry missing")
        self.assertTrue(e["deploy"].startswith("ansible:"),
                        f"desktop_standard deploy is not ansible: "
                        f"{e['deploy']}")
        self.assertEqual(e["dest"], "desktop-standard.sh")
        self.assertEqual(e["source"], "scripts/devin/desktop-standard.sh")


class JudgeLocalBin(unittest.TestCase):
    def test_drift_is_a_violation(self):
        lb = local_bin({"d": entry(want="aaaa", got="bbbb")})
        v, _ = fh.judge("tony-dell", probe_with(lb), {})
        hits = [m for k, m in v if k == "local-bin"]
        self.assertEqual(len(hits), 1)
        self.assertIn("~/.local/bin/x.sh", hits[0])
        self.assertIn("aaaa", hits[0])
        self.assertIn("bbbb", hits[0])

    def test_match_is_clean(self):
        lb = local_bin({"d": entry()})
        v, _ = fh.judge("tony-dell", probe_with(lb), {})
        self.assertFalse([k for k, _ in v if k == "local-bin"])

    def test_missing_required_flags_missing_optional_does_not(self):
        lb = local_bin({
            "req": entry(dest="req.sh", required=True, exists=False,
                         got=None),
            "opt": entry(dest="opt.sh", required=False, exists=False,
                         got=None),
        })
        v, _ = fh.judge("tony-dell", probe_with(lb), {})
        hits = [m for k, m in v if k == "local-bin"]
        self.assertEqual(len(hits), 1)
        self.assertIn("req.sh missing", hits[0])
        self.assertNotIn("opt.sh", hits[0])

    def test_other_hosts_entries_are_skipped(self):
        lb = local_bin({"d": entry(hosts=("tony-omen",), want="aaaa",
                                   got="bbbb")})
        v, _ = fh.judge("tony-dell", probe_with(lb), {})
        self.assertFalse([k for k, _ in v if k == "local-bin"])

    def test_unreadable_manifest_is_a_note_not_violation(self):
        v, notes = fh.judge("tony-dell", probe_with(local_bin({}, ok=False)),
                            {})
        self.assertFalse([k for k, _ in v if k == "local-bin"])
        self.assertTrue(any("local-bin deploy manifest" in n
                            for n in notes))

    def test_unreadable_source_is_unjudged_note(self):
        lb = local_bin({"d": entry(want=None, got="bbbb")})
        v, notes = fh.judge("tony-dell", probe_with(lb), {})
        self.assertFalse([k for k, _ in v if k == "local-bin"])
        self.assertTrue(any("unjudged" in n for n in notes))


if __name__ == "__main__":
    unittest.main()
