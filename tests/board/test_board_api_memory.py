"""Tests for board-api POST /memory (card nesttools-door-mddb-writes,
SEC-1911): the mddb write door.

Covers do_memory policy enforcement — registry-bank ACLs (writable,
write_policy=confirmed, allowed_tools for actor=ada), {instance}
expansion, collection->bank reverse resolution, door-policy
collections (required/optional/none/unlisted), op allowlists, actor
allowlists, mddb instance routing, and the put/delete -> add/delete
upstream mapping. Upstream _mddb_post_at is stubbed; policy/banks files
are redirected to tmp YAML like the backup-heartbeat tests.
"""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]

BANKS_YML = """
banks:
  general:
    mddb_collection: ada-ha-bank-general
    writable: true
    write_policy: confirmed
    allowed_tools: [ada_remember, ada_forget]
  personal:
    mddb_collection: ada-ha-bank-personal-{instance}
    writable: true
    write_policy: direct
    allowed_tools: [ada_remember]
  readonly-bank:
    mddb_collection: ada-ha-bank-readonly
    writable: false
    write_policy: confirmed
    allowed_tools: []
"""

POLICY_YML = """
mddb_banks:
  leader:
    env: TEST_LEADER_URL
    default: "http://leader.test/v1"
  ops:
    env: TEST_OPS_URL
    default: "http://ops.test/v1"
routes:
  "ada-cms-pages": cms_missing_on_purpose
  default: leader
collections:
  devin-lesson-bank:
    bank: leader
    door: required
    verdict: door-required
    ops: [put]
    actors: [devin, chaba]
  device-telemetry:
    bank: ops
    door: optional
    verdict: accepted-risk
    ops: [put]
  host-logs:
    bank: ops
    door: none
    verdict: accepted-risk
    ops: []
"""


def _load():
    spec = importlib.util.spec_from_file_location(
        "board_api_memory", REPO / "scripts" / "board" / "board-api.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class DoMemoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()
        cls.tmp = tempfile.TemporaryDirectory()
        t = Path(cls.tmp.name)
        cls._saved = {
            "MDDB_DOOR_POLICY": cls.mod.MDDB_DOOR_POLICY,
            "MEMORY_BANKS_FILE": cls.mod.MEMORY_BANKS_FILE,
            "_MEMORY_DOOR_CACHE": dict(cls.mod._MEMORY_DOOR_CACHE),
            "_mddb_post_at": cls.mod._mddb_post_at,
        }
        cls.mod.MDDB_DOOR_POLICY = t / "door.yml"
        cls.mod.MEMORY_BANKS_FILE = t / "banks.yml"
        cls.mod.MDDB_DOOR_POLICY.write_text(POLICY_YML)
        cls.mod.MEMORY_BANKS_FILE.write_text(BANKS_YML)
        cls.mod._MEMORY_DOOR_CACHE.clear()
        cls.calls = []
        cls.mod._mddb_post_at = (
            lambda base, path, payload, timeout=30:
            cls._fake(base, path, payload))

    @classmethod
    def tearDownClass(cls):
        for k, v in cls._saved.items():
            setattr(cls.mod, k, v)
        cls.tmp.cleanup()

    @classmethod
    def _fake(cls, base, path, payload):
        cls.calls.append((base, path, payload))
        return {"ok": True}

    def setUp(self):
        self.calls.clear()

    # --- registry bank path -------------------------------------------------

    def test_bank_put_routes_to_leader(self):
        r = self.mod.do_memory(
            {"op": "put", "bank": "general", "key": "k1",
             "contentMd": "hi", "confirmed": True,
             "tool": "ada_remember"}, "devin")
        self.assertEqual(r["collection"], "ada-ha-bank-general")
        self.assertEqual(r["mddb_bank"], "leader")
        base, path, payload = self.calls[0]
        self.assertEqual(base, "http://leader.test/v1")
        self.assertEqual(path, "add")
        self.assertEqual(payload["collection"], "ada-ha-bank-general")
        self.assertEqual(payload["key"], "k1")

    def test_confirmed_bank_requires_confirmed_assertion(self):
        with self.assertRaises(ValueError):
            self.mod.do_memory(
                {"op": "put", "bank": "general", "key": "k",
                 "contentMd": "x", "tool": "ada_remember"}, "ada")

    def test_ada_actor_enforces_allowed_tools(self):
        with self.assertRaises(ValueError):
            self.mod.do_memory(
                {"op": "put", "bank": "general", "key": "k",
                 "contentMd": "x", "confirmed": True,
                 "tool": "ada_ops"}, "ada")
        # non-ada actors are operator identities — allowed_tools advisory
        r = self.mod.do_memory(
            {"op": "put", "bank": "general", "key": "k",
             "contentMd": "x", "confirmed": True}, "devin")
        self.assertIn("message", r)

    def test_writable_false_refused(self):
        with self.assertRaises(ValueError):
            self.mod.do_memory(
                {"op": "put", "bank": "readonly-bank", "key": "k",
                 "contentMd": "x", "confirmed": True}, "devin")

    def test_instance_pattern_bank_requires_instance(self):
        with self.assertRaises(ValueError):
            self.mod.do_memory(
                {"op": "put", "bank": "personal", "key": "k",
                 "contentMd": "x"}, "ada")
        r = self.mod.do_memory(
            {"op": "put", "bank": "personal", "instance": "tony",
             "key": "k", "contentMd": "x", "tool": "ada_remember"},
            "ada")
        self.assertEqual(r["collection"], "ada-ha-bank-personal-tony")

    def test_collection_reverse_resolves_to_bank(self):
        r = self.mod.do_memory(
            {"op": "delete", "collection": "ada-ha-bank-general",
             "key": "k", "confirmed": True, "tool": "ada_forget"}, "ada")
        self.assertEqual(r["bank"], "general")
        _b, path, _p = self.calls[0]
        self.assertEqual(path, "delete")

    def test_collection_instance_pattern_reverse(self):
        r = self.mod.do_memory(
            {"op": "put", "collection": "ada-ha-bank-personal-kk",
             "key": "k", "contentMd": "x", "tool": "ada_remember"},
            "ada")
        self.assertEqual(r["bank"], "personal")
        self.assertEqual(r["collection"], "ada-ha-bank-personal-kk")

    # --- policy collections -------------------------------------------------

    def test_door_required_collection_put(self):
        r = self.mod.do_memory(
            {"op": "put", "collection": "devin-lesson-bank", "key": "l/1",
             "contentMd": "lesson"}, "devin")
        self.assertEqual(r["mddb_bank"], "leader")
        base, path, _p = self.calls[0]
        self.assertEqual((base, path), ("http://leader.test/v1", "add"))

    def test_door_required_actor_allowlist(self):
        with self.assertRaises(ValueError):
            self.mod.do_memory(
                {"op": "put", "collection": "devin-lesson-bank",
                 "key": "k", "contentMd": "x"}, "ada")

    def test_optional_collection_accepts(self):
        r = self.mod.do_memory(
            {"op": "put", "collection": "device-telemetry",
             "key": "dev/1", "meta": {"ts": 1}}, "ada")
        self.assertEqual(r["mddb_bank"], "ops")
        base, _p, _pay = self.calls[0]
        self.assertEqual(base, "http://ops.test/v1")

    def test_door_none_refused(self):
        with self.assertRaises(ValueError):
            self.mod.do_memory(
                {"op": "put", "collection": "host-logs", "key": "k",
                 "contentMd": "x"}, "devin")

    def test_unlisted_collection_refused(self):
        with self.assertRaises(ValueError):
            self.mod.do_memory(
                {"op": "put", "collection": "never-heard-of-it",
                 "key": "k", "contentMd": "x"}, "devin")

    def test_op_not_in_rule_ops_refused(self):
        with self.assertRaises(ValueError):
            self.mod.do_memory(
                {"op": "delete", "collection": "devin-lesson-bank",
                 "key": "k"}, "devin")

    # --- shape validation ----------------------------------------------------

    def test_bad_op_and_missing_key(self):
        with self.assertRaises(ValueError):
            self.mod.do_memory({"op": "wipe", "key": "k"}, "devin")
        with self.assertRaises(ValueError):
            self.mod.do_memory({"op": "put", "key": ""}, "devin")
        with self.assertRaises(ValueError):
            self.mod.do_memory({"op": "put", "key": "k"}, "devin")

    def test_put_needs_content_or_meta(self):
        with self.assertRaises(ValueError):
            self.mod.do_memory(
                {"op": "put", "collection": "device-telemetry",
                 "key": "k"}, "ada")

    def test_meta_values_normalized_to_lists(self):
        self.mod.do_memory(
            {"op": "put", "collection": "device-telemetry", "key": "k",
             "meta": {"ts": 5, "tags": ["a"]}}, "ada")
        _b, _p, payload = self.calls[0]
        self.assertEqual(payload["meta"]["ts"], [5])
        self.assertEqual(payload["meta"]["tags"], ["a"])

    def test_collection_name_shape(self):
        with self.assertRaises(ValueError):
            self.mod.do_memory(
                {"op": "put", "collection": "bad name!", "key": "k",
                 "contentMd": "x"}, "devin")


if __name__ == "__main__":
    unittest.main()
