"""Contract tests for lane retirement and runner-tooling pins.

Two drift failure modes from the 2026-11-20 Jules purge:

1. A lane is marked REMOVED in ssot.devnest-lanes.yml but a downstream
   allowlist still carries it. What actually merged upstream deleted
   scripts/jules/jules.py while runner-agent.py still had 107 Jules refs
   — a half-purge that every self-heal sync then propagated faithfully.
2. A deployable tool changed without its content pin being bumped.
   sync-runner-tools.sh refuses an unpinned/mismatched source, so the
   fleet silently keeps running the previous build.

Pure source / AST / JSON inspection: no network, git, or systemd.

No network, no git, no systemd — every seam is a file read.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LANES = REPO / "docs" / "ssot" / "infrastructure" / "ssot.devnest-lanes.yml"
SYNC_SCRIPT = REPO / "scripts" / "devin" / "sync-runner-tools.sh"
MANIFEST = REPO / "scripts" / "devin" / "runner-tooling.manifest.json"

RETIRE_RE = re.compile(r"^\s*(removed|retired|deprecated|disabled|dead)\b",
                       re.I)
SYNC_RE = re.compile(r'^_sync_one\s+"([^"]+)"\s+"([^"]+)"')


def retired_lanes() -> list[str]:
    """Lane ids whose SSOT status declares the lane gone."""
    import yaml

    doc = yaml.safe_load(LANES.read_text()) or {}
    lanes = doc.get("lanes") or {}
    return sorted(
        key for key, val in lanes.items()
        if isinstance(val, dict)
        and RETIRE_RE.match(str(val.get("status") or ""))
    )


def literal_strings(node: ast.AST) -> set[str]:
    """String members of a literal set/list/tuple, or keys of a dict."""
    out: set[str] = set()
    if isinstance(node, (ast.Set, ast.List, ast.Tuple)):
        for elt in node.elts:
            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                out.add(elt.value)
    elif isinstance(node, ast.Dict):
        for key in node.keys:
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                out.add(key.value)
    return out


def module_assignments(path: Path) -> dict[str, ast.AST]:
    """Top-level NAME = <literal> assignments, keyed by name."""
    tree = ast.parse(path.read_text())
    out: dict[str, ast.AST] = {}
    for node in tree.body:
        targets = (node.targets if isinstance(node, ast.Assign)
                   else [node.target] if isinstance(node, ast.AnnAssign) else [])
        for target in targets:
            if isinstance(target, ast.Name):
                out[target.id] = node.value
    return out


def sync_targets() -> list[tuple[str, str]]:
    """(source, dest) pairs from sync-runner-tools.sh's _sync_one calls."""
    return [(m.group(1), m.group(2))
            for line in SYNC_SCRIPT.read_text().splitlines()
            if (m := SYNC_RE.match(line))]


class RetiredLaneContractTest(unittest.TestCase):
    def test_ssot_still_declares_jules_retired(self):
        # If someone edits the SSOT back to "live", the contract below
        # loses its subject — fail loudly instead of passing vacuously.
        self.assertIn("jules", retired_lanes())

    def test_retired_lanes_absent_from_executor_tables(self):
        tables = {
            "scripts/board/dispatch_repos.py": ("EXECUTORS",
                                                "LANE_EXECUTORS",
                                                "LANE_MODELS"),
            "scripts/board/runner-agent.py": ("EXECUTORS",),
        }
        retired = set(retired_lanes())
        for rel, names in tables.items():
            assigns = module_assignments(REPO / rel)
            for name in names:
                self.assertIn(name, assigns, f"{rel} lost table {name}")
                granted = literal_strings(assigns[name])
                for lane in retired:
                    self.assertNotIn(
                        lane, granted,
                        f"{rel}:{name} still grants retired lane {lane!r}")

    def test_retired_lanes_absent_from_board_api_allowlist(self):
        tree = ast.parse((REPO / "scripts" / "board" / "board-api.py").read_text())
        allowed: set[str] = set()
        for node in ast.walk(tree):
            if (isinstance(node, ast.Compare)
                    and any(isinstance(op, ast.NotIn) for op in node.ops)
                    and isinstance(node.left, ast.Name)
                    and node.left.id == "lane"):
                for comparator in node.comparators:
                    allowed |= literal_strings(comparator)
        self.assertTrue(allowed, "board-api lane allowlist not found")
        for lane in retired_lanes():
            self.assertNotIn(
                lane, allowed,
                f"board-api still accepts new pins on retired lane {lane!r}")

    def test_retired_lane_client_scripts_absent(self):
        for lane in retired_lanes():
            client_dir = REPO / "scripts" / lane
            self.assertFalse(
                client_dir.exists(),
                f"retired lane {lane!r} still has {client_dir.relative_to(REPO)}/")


class LaneCatalogHygieneTest(unittest.TestCase):
    """Catalog-shape guards (card devnest-lanes-catalog-drift-guard).

    Born 2026-12-25: ssot.devnest-lanes.yml carried nlm_batch twice
    verbatim — yaml.safe_load keeps only the LAST duplicate key, so the
    drift was invisible to every consumer — and the removed jules lane
    kept its full live spec under a REMOVED status line. These tests
    fail on both shapes.
    """

    @staticmethod
    def _lanes_node():
        import yaml
        root = yaml.compose(LANES.read_text())
        for key, val in (root.value if root else []):
            if getattr(key, "value", None) == "lanes":
                return val
        return None

    @staticmethod
    def _lanes_doc() -> dict:
        import yaml
        doc = yaml.safe_load(LANES.read_text()) or {}
        return doc.get("lanes") or {}

    def test_no_duplicate_lane_keys(self):
        # safe_load silently keeps the last dup — inspect the compose
        # node so a repeated `  <lane>:` line fails loudly instead.
        node = self._lanes_node()
        self.assertIsNotNone(node, "ssot.devnest-lanes.yml lost lanes:")
        keys = [getattr(k, "value", str(k)) for k, _ in node.value]
        dups = sorted({k for k in keys if keys.count(k) > 1})
        self.assertEqual(dups, [],
                         f"duplicate lane keys in {LANES.name}: {dups}")

    def test_retired_lanes_are_tombstones(self):
        # A retired lane must not keep a runnable spec: executor has to
        # read as none/removed and task_classes must be empty — the
        # jules entry kept ~40 lines of live-looking executor/verifier
        # text under 'status: REMOVED' until 2026-12-25.
        doc = self._lanes_doc()
        dead_prefixes = ("none", "n/a", "removed", "retired", "dead", "-")
        for lane in retired_lanes():
            with self.subTest(lane=lane):
                val = doc.get(lane) or {}
                ex = str(val.get("executor") or "").strip().lower()
                self.assertTrue(
                    ex.startswith(dead_prefixes),
                    f"{lane}: retired lane still declares executor {ex!r}")
                self.assertIn(
                    val.get("task_classes"), (None, [], ""),
                    f"{lane}: retired lane still lists task_classes")

class ToolingPinTest(unittest.TestCase):
    def setUp(self):
        manifest = json.loads(MANIFEST.read_text())
        self.pins = manifest["tools"]

    def test_every_synced_tool_is_pinned(self):
        targets = sync_targets()
        self.assertTrue(targets, "no _sync_one calls found — parser drifted")
        self.assertEqual({src for src, _ in targets},
                         {v["source"] for v in self.pins.values()},
                         "manifest sources must cover exactly the synced tools")
        self.assertEqual({Path(dest).name for _, dest in targets},
                         {v["dest"] for v in self.pins.values()},
                         "manifest dests must cover exactly the installed names")

    def test_pin_hashes_match_sources(self):
        for key, pin in self.pins.items():
            source = REPO / pin["source"]
            self.assertTrue(source.exists(), f"{key}: missing {pin['source']}")
            got = hashlib.sha256(source.read_bytes()).hexdigest()
            self.assertEqual(
                got, pin["sha256"],
                f"{key}: source changed without a pin bump — update "
                f"{MANIFEST.relative_to(REPO)} in the same commit")

    def test_pin_hashes_are_full_sha256(self):
        for key, pin in self.pins.items():
            self.assertRegex(pin["sha256"], r"^[0-9a-f]{64}$",
                             f"{key}: pin must be a full lowercase sha256")


class CatalogV2Test(unittest.TestCase):
    """schemaVersion 2 fields (OPS-3151): class/delivery/scope are the
    declared write-path + managed-ness contract; pins stay in `tools`."""

    CLASSES = {"required", "leaf", "catalog-only"}
    DELIVERIES = {"ansible", "repo-sync", "self-update", "manual"}

    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(MANIFEST.read_text())

    def test_schema_version_is_2(self):
        self.assertEqual(self.doc.get("schemaVersion"), 2)

    def test_every_tool_declares_class_and_delivery(self):
        for key, pin in self.doc["tools"].items():
            with self.subTest(tool=key):
                self.assertIn(pin.get("class"), self.CLASSES)
                delivery = pin.get("delivery")
                self.assertIsInstance(delivery, list)
                self.assertTrue(delivery)
                for d in delivery:
                    self.assertIn(d, self.DELIVERIES)
                self.assertTrue(pin.get("scope"))
                self.assertTrue(pin.get("update_policy"))

    def test_leaf_semantics_preserved(self):
        # The non-required tools must stay leaf — sync-runner-tools.sh
        # never bootstraps them (_provisioned() returns 1 for unknown names).
        leaf = {k for k, v in self.doc["tools"].items()
                if v.get("class") == "leaf"}
        self.assertEqual(leaf, {"devin_dispatch_watch", "claude_dispatch",
                                "agy_dispatch",
                                "devin_dispatch_prune", "dispatch_queue",
                                "dispatch_repos", "card_schema",
                                "cards_dump", "report_ledger_rs",
                                "board_invariants_rs", "ref_dup_audit_rs"})
        required = {k for k, v in self.doc["tools"].items()
                    if v.get("class") == "required"}
        self.assertEqual(required, {"runner_agent", "devin_dispatch"})

    def test_external_section_points_not_duplicates(self):
        ext = self.doc.get("external") or {}
        self.assertEqual(len(ext), 5)
        for key, e in ext.items():
            with self.subTest(external=key):
                self.assertEqual(
                    e.get("catalog"),
                    "docs/ssot/infrastructure/ssot.software-versions.yml")
                self.assertTrue((REPO / e["catalog"]).is_file())
                # pointer only — no source/dest/sha256 copies allowed
                for banned in ("source", "dest", "sha256"):
                    self.assertNotIn(banned, e)

    def test_package_managed_filters_present(self):
        pkg = self.doc.get("package_managed") or {}
        for section in ("names", "prefixes", "patterns", "link_markers"):
            self.assertTrue(pkg.get(section), f"package_managed.{section}")

    def test_deploys_section_present_and_disjoint(self):
        deploys = self.doc.get("deploys") or {}
        self.assertGreater(len(deploys), 40)
        tool_dests = {v["dest"] for v in self.doc["tools"].values()}
        for key, e in deploys.items():
            with self.subTest(deploy=key):
                self.assertNotIn(e["dest"], tool_dests)
                self.assertIn(e.get("class"), self.CLASSES)
                self.assertIsInstance(e.get("delivery"), list)

    def test_catalog_only_section_shape_and_disjoint(self):
        # OPS-3186: rendered/inline/host-local installs with no
        # byte-checkable source. Presence cataloged per hosts; the audit
        # subtracts dest from UNCATALOGED without any hash — so entries
        # must never collide with a byte-checked tools/deploys dest.
        cat = self.doc.get("catalog_only") or {}
        self.assertTrue(cat)
        claimed = ({v["dest"] for v in self.doc["tools"].values()}
                   | {e["dest"] for e in self.doc["deploys"].values()})
        for key, e in cat.items():
            with self.subTest(catalog_only=key):
                self.assertTrue(e.get("dest"))
                self.assertNotIn(e["dest"], claimed)
                self.assertIsInstance(e.get("hosts"), list)
                self.assertTrue(e["hosts"])
                delivery = e.get("delivery")
                self.assertIsInstance(delivery, list)
                for d in delivery:
                    self.assertIn(d, self.DELIVERIES)
                self.assertTrue(e.get("source"))
                self.assertTrue(e.get("note"))


class ToolingPinGateMergeTest(unittest.TestCase):
    """Regression for the ops-1036 conflict-resolution shape (OPS-1326).

    Both parents are individually consistent: master has its source and
    matching pin, the session branch has its source and matching pin.
    Taking the SOURCE from one parent and the MANIFEST (pins) from the
    other merges cleanly but leaves a stale pin that sync-runner-tools.sh
    refuses to install — all six hosts drift. The husky pre-merge-commit
    gate and the merge-sweep contract check must catch that committed
    pair, not either side alone.

    Pure-function tests: no git, network, or systemd.
    """

    SOURCE = "scripts/board/runner-agent.py"
    UNRELATED = "docs/readme.md"
    BRANCH_SHA = hashlib.sha256(b"branch source bytes").hexdigest()
    MASTER_SHA = hashlib.sha256(b"master source bytes").hexdigest()

    @classmethod
    def setUpClass(cls):
        # scripts/board is not on sys.path under pytest; load by path.
        spec = importlib.util.spec_from_file_location(
            "chaba_tooling_pin_gate",
            REPO / "scripts" / "board" / "tooling_pin_gate.py")
        cls.gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.gate)

    @classmethod
    def _pins(cls, sha):
        return {"runner_agent": (cls.SOURCE, sha)}

    def test_source_from_branch_pins_from_master_blocks(self):
        master_pins = self._pins(self.MASTER_SHA)
        merged_pins = dict(master_pins)              # manifest from master
        bad = self.gate.find_mismatches(
            merged_pins, master_pins,
            lambda src: self.BRANCH_SHA,             # source from branch
            {self.SOURCE, self.gate.MANIFEST})
        self.assertEqual([(k, got) for k, _, got, _ in bad],
                         [("runner_agent", self.BRANCH_SHA)])

    def test_source_from_master_pins_from_branch_blocks(self):
        master_pins = self._pins(self.MASTER_SHA)
        merged_pins = self._pins(self.BRANCH_SHA)    # manifest from branch
        bad = self.gate.find_mismatches(
            merged_pins, master_pins,
            lambda src: self.MASTER_SHA,             # source from master
            {self.SOURCE, self.gate.MANIFEST})
        self.assertEqual([key for key, _, _, _ in bad], ["runner_agent"])

    def test_both_sides_from_branch_is_clean(self):
        master_pins = self._pins(self.MASTER_SHA)
        merged_pins = self._pins(self.BRANCH_SHA)
        bad = self.gate.find_mismatches(
            merged_pins, master_pins,
            lambda src: self.BRANCH_SHA,
            {self.SOURCE, self.gate.MANIFEST})
        self.assertEqual(bad, [])

    def test_untouched_inherited_mismatch_does_not_block(self):
        # master is already stale and this commit touches only docs —
        # an inherited mismatch must block unrelated work.
        master_pins = self._pins("stale-pin-from-master")
        bad = self.gate.find_mismatches(
            dict(master_pins), dict(master_pins),
            lambda src: self.BRANCH_SHA, {self.UNRELATED})
        self.assertEqual(bad, [])

    def test_source_change_without_pin_bump_blocks(self):
        head_pins = self._pins(self.MASTER_SHA)
        bad = self.gate.find_mismatches(
            dict(head_pins), head_pins,
            lambda src: self.BRANCH_SHA, {self.SOURCE})
        self.assertEqual([key for key, _, _, _ in bad], ["runner_agent"])

    def test_pin_change_without_source_change_blocks(self):
        head_pins = self._pins(self.MASTER_SHA)
        bad = self.gate.find_mismatches(
            self._pins(self.BRANCH_SHA), head_pins,
            lambda src: self.MASTER_SHA, {self.gate.MANIFEST})
        self.assertEqual([key for key, _, _, _ in bad], ["runner_agent"])

    def test_relevant_paths_covers_manifest_and_sources(self):
        pins = self._pins(self.MASTER_SHA)
        self.assertEqual(self.gate.relevant_paths(pins),
                         {self.gate.MANIFEST, self.SOURCE})

    def test_parse_pins_tolerates_malformed_manifest(self):
        self.assertEqual(self.gate.parse_pins(b"not json"), {})


if __name__ == "__main__":
    unittest.main()
