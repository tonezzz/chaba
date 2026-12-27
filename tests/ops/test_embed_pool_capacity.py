"""embed-pool Phase 2 coverage (card embed-pool-capacity-aware-racing,
MEM-1883): the capacity producer's measurement/publish contract and
the shim's capacity tiering — saturated/not-ready upstreams join late,
unknown/stale records never penalize, dead-cooldown stays the hard
floor, and an all-penalized pool degrades to racing everything.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# Shim reads env at import — pin a two-upstream pool before loading.
os.environ.setdefault("EMBED_POOL_UPSTREAMS",
                      "http://u1:11434,http://u2:11434")
os.environ.setdefault("EMBED_POOL_DEFER_UPSTREAMS",
                      "http://d1:11434")
os.environ.setdefault("EMBED_POOL_ADDR", "127.0.0.1:19999")
shim = _load("embed_pool_shim_under_test",
             REPO / "scripts/nest/embed-pool-shim.py")
prod = _load("embed_pool_capacity_producer",
             REPO / "scripts/embed/embed-pool-capacity-producer.py")

NOW = int(time.time())


def rec(upstream, ready=True, lpc=0.5, qd=0, age_s=0):
    return {"upstream": upstream, "embed_ready": ready,
            "load_per_core": lpc, "queue_depth": qd,
            "ts": NOW - age_s}


class DocCapacityTest(unittest.TestCase):
    def test_contentmd_json(self):
        d = {"contentMd": json.dumps(rec("http://a:1")) + "\n"}
        out = shim._doc_capacity(d)
        self.assertEqual(out["upstream"], "http://a:1")
        self.assertTrue(out["embed_ready"])

    def test_meta_fallback(self):
        d = {"meta": {"upstream": ["http://b:2"],
                      "embed_ready": ["false"],
                      "load_per_core": ["3.5"],
                      "queue_depth": ["12"]}}
        out = shim._doc_capacity(d)
        self.assertEqual(out["upstream"], "http://b:2")
        self.assertFalse(out["embed_ready"])
        self.assertEqual(out["load_per_core"], "3.5")

    def test_trailing_slash_normalized_and_missing_rejected(self):
        d = {"contentMd": json.dumps(rec("http://c:3/"))}
        self.assertEqual(shim._doc_capacity(d)["upstream"], "http://c:3")
        self.assertIsNone(shim._doc_capacity({"contentMd": "{}"}))
        self.assertIsNone(shim._doc_capacity({"contentMd": "not json"}))


class CapOkTest(unittest.TestCase):
    def setUp(self):
        shim._cap["by_upstream"] = {}
        shim._cap["fetched_at"] = 0.0
        # capacity enabled for these tests
        self._url = mock.patch.object(shim, "CAP_URL", "http://mddb/v1")
        self._url.start()
        self.addCleanup(self._url.stop)

    def test_disabled_when_no_url(self):
        with mock.patch.object(shim, "CAP_URL", ""):
            self.assertTrue(shim._cap_ok("http://x:1"))

    def test_unknown_upstream_not_penalized(self):
        self.assertTrue(shim._cap_ok("http://x:1"))

    def test_saturated_by_load_and_queue(self):
        shim._cap["by_upstream"]["http://x:1"] = rec(
            "http://x:1", lpc=shim.SAT_LOAD_CORE, qd=0)
        self.assertFalse(shim._cap_ok("http://x:1"))
        shim._cap["by_upstream"]["http://x:1"] = rec(
            "http://x:1", lpc=0.1, qd=shim.SAT_QUEUE_DEPTH)
        self.assertFalse(shim._cap_ok("http://x:1"))

    def test_not_ready_penalized(self):
        shim._cap["by_upstream"]["http://x:1"] = rec(
            "http://x:1", ready=False)
        self.assertFalse(shim._cap_ok("http://x:1"))

    def test_stale_record_treated_unknown(self):
        shim._cap["by_upstream"]["http://x:1"] = rec(
            "http://x:1", ready=False, age_s=shim.CAP_STALE_S + 60)
        self.assertTrue(shim._cap_ok("http://x:1"))

    def test_healthy_passes(self):
        shim._cap["by_upstream"]["http://x:1"] = rec("http://x:1")
        self.assertTrue(shim._cap_ok("http://x:1"))


class SplitByCapacityTest(unittest.TestCase):
    def setUp(self):
        shim._cap["by_upstream"] = {}
        self._url = mock.patch.object(shim, "CAP_URL", "http://mddb/v1")
        self._url.start()
        self.addCleanup(self._url.stop)

    def test_all_penalized_races_everything(self):
        for u in ("http://u1:11434", "http://u2:11434"):
            shim._cap["by_upstream"][u] = rec(u, ready=False)
        pref, delayed = shim._split_by_capacity(
            ["http://u1:11434", "http://u2:11434"])
        self.assertEqual(sorted(pref),
                         ["http://u1:11434", "http://u2:11434"])
        self.assertEqual(delayed, [])

    def test_mixed_splits(self):
        shim._cap["by_upstream"]["http://u2:11434"] = rec(
            "http://u2:11434", ready=False)
        pref, delayed = shim._split_by_capacity(
            ["http://u1:11434", "http://u2:11434"])
        self.assertEqual(pref, ["http://u1:11434"])
        self.assertEqual(delayed, ["http://u2:11434"])


class ProducerTest(unittest.TestCase):
    def test_upstream_url_prefers_override(self):
        cfg = {"upstream": "http://127.0.0.1:11447/",
               "tailnet_ip": "100.1.2.3", "port": 11434}
        self.assertEqual(prod.upstream_url(cfg), "http://127.0.0.1:11447")
        cfg2 = {"tailnet_ip": "100.1.2.3", "port": 11434}
        self.assertEqual(prod.upstream_url(cfg2),
                         "http://100.1.2.3:11434")

    def test_probe_candidates_loopback_first(self):
        cfg = {"tailnet_ip": "100.1.2.3", "port": 11434}
        self.assertEqual(prod.probe_candidates(cfg, None),
                         ["http://127.0.0.1:11434",
                          "http://100.1.2.3:11434"])
        self.assertEqual(
            prod.probe_candidates(cfg, "http://127.0.0.1:9"),
            ["http://127.0.0.1:9"])

    def test_queue_depth_counts_established_local_port(self):
        port_hex = f"{11434:04X}"
        fake = (
            "  sl  local_address rem_address   st\n"
            f"   0: 0100007F:{port_hex} 0100007F:1234 01\n"   # ESTAB -> count
            f"   1: 0100007F:{port_hex} 0100007F:1235 06\n"   # TIME_WAIT -> no
            f"   2: 0100007F:3039 0100007F:{port_hex} 01\n"   # wrong local port
            f"   3: 00000000:{port_hex} 00000000:0000 0A\n"   # LISTEN -> no
        )
        with tempfile.TemporaryDirectory() as td:
            p1, p2 = Path(td) / "tcp", Path(td) / "tcp6"
            p1.write_text(fake)
            p2.write_text("  sl  local_address rem_address   st\n")
            with mock.patch.object(prod, "NET_TCP_PATHS",
                                   (str(p1), str(p2))):
                self.assertEqual(prod.queue_depth(11434), 1)

    def test_load_per_core_uses_5m_load(self):
        with mock.patch.object(prod.os, "getloadavg",
                               return_value=(10.0, 4.0, 2.0)), \
             mock.patch.object(prod.os, "cpu_count", return_value=4):
            self.assertEqual(prod.load_per_core(), 1.0)

    def test_collect_shape_and_upstream(self):
        doc = {"hosts": {"idc02": {"tailnet_ip": "100.1.2.3",
                                   "port": 11434}},
               "pool": {"model_space": "bge-m3"}}
        args = mock.Mock(probe="http://127.0.0.1:11434", port=None,
                         timeout=1)
        with mock.patch.object(prod, "probe_ollama",
                               return_value={"ready": True,
                                             "base":
                                             "http://127.0.0.1:11434",
                                             "detail": "ok"}), \
             mock.patch.object(prod, "queue_depth", return_value=2), \
             mock.patch.object(prod, "load_per_core", return_value=0.4):
            recd = prod.collect("idc02", doc, args)
        self.assertEqual(recd["host"], "idc02")
        self.assertEqual(recd["upstream"], "http://100.1.2.3:11434")
        self.assertTrue(recd["embed_ready"])
        self.assertEqual(recd["queue_depth"], 2)
        self.assertEqual(recd["queue_port"], 11434)

    def test_collect_unknown_host_rejected(self):
        args = mock.Mock(probe=None, port=None, timeout=1)
        with self.assertRaises(SystemExit):
            prod.collect("ghost", {"hosts": {}}, args)


class RenderCapacityEnvTest(unittest.TestCase):
    """pool.capacity renders into the shim drop-in env."""

    @classmethod
    def setUpClass(cls):
        cls.render = _load("embed_pool_render_under_test",
                           REPO / "scripts/embed-pool-render.py")
        cls.doc = cls.render.load_ssot()

    def test_capacity_env_rendered(self):
        content = self.render.render_content(self.doc)
        self.assertIn("EMBED_POOL_CAPACITY_URL="
                      "http://100.102.134.91:11023/v1", content)
        self.assertIn("EMBED_POOL_CAPACITY_COLLECTION="
                      "embed-pool-capacity", content)
        self.assertIn("EMBED_POOL_CAPACITY_DEFER_MS=4000", content)
        self.assertIn("EMBED_POOL_SAT_LOAD_CORE=2.0", content)
        self.assertIn("EMBED_POOL_SAT_QUEUE_DEPTH=8", content)
        self.assertIn("EMBED_POOL_ABORT_LOSERS=0", content)

    def test_capacity_absent_means_no_env(self):
        import copy
        doc = copy.deepcopy(self.doc)
        doc["pool"].pop("capacity", None)
        content = self.render.render_content(doc)
        self.assertNotIn("EMBED_POOL_CAPACITY", content)


if __name__ == "__main__":
    unittest.main()
